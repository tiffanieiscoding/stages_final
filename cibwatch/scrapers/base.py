"""Outils communs : client HTTP poli, navigateur à la demande, lecture d'une fiche."""
from __future__ import annotations

import json
import logging
import re
import time
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from ..models import Offer, ScrapeError
from ..text import html_to_text, norm

log = logging.getLogger("cibwatch")
UA = "Mozilla/5.0 (compatible; cib-stage-watch/1.0; personal job alert)"
RETRY = {429, 500, 502, 503, 504}


class Context:
    """Ressources d'une banque pendant une exécution (une instance par thread)."""

    def __init__(self, delay: float = 1.0, transport: httpx.BaseTransport | None = None):
        self.delay, self._last = delay, 0.0
        self.http = httpx.Client(
            timeout=30, follow_redirects=True, transport=transport,
            headers={"User-Agent": UA, "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"})
        self._pw = self._browser = None
        self.json_urls: list[str] = []      # XHR JSON observés (affichés par « doctor »)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.http.close()
        for res in (self._browser, self._pw):
            try:
                if res:
                    res.close() if res is self._browser else res.stop()
            except Exception:               # noqa: BLE001 - fermeture best effort
                pass

    def request(self, method: str, url: str, **kw) -> httpx.Response:
        """Requête espacée, avec 3 essais sur les erreurs passagères. Un 401/403 n'est pas contourné."""
        err = ""
        for attempt in range(3):
            time.sleep(max(0.0, self.delay - (time.monotonic() - self._last)))
            try:
                r = self.http.request(method, url, **kw)
            except httpx.HTTPError as e:
                err = f"{type(e).__name__}: {e}"
            else:
                if r.status_code < 400:
                    return r
                err = f"HTTP {r.status_code}"
                if r.status_code not in RETRY:
                    break
            finally:
                self._last = time.monotonic()
            time.sleep(self.delay * 2 ** attempt)
        raise ScrapeError(f"{err} sur {urlparse(url).netloc}")

    def render(self, url: str, scrolls: int = 4) -> tuple[str, list]:
        """Rend une page avec Playwright -> (html, réponses JSON reçues par la page)."""
        if self._browser is None:
            from playwright.sync_api import sync_playwright   # import tardif : inutile pour l'HTTP
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(headless=True)
        page = self._browser.new_page(locale="fr-FR")
        responses: list = []
        page.on("response", lambda r: responses.append(r)
                if "json" in r.headers.get("content-type", "") else None)
        try:
            resp = page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            if resp and resp.status >= 400:
                raise ScrapeError(f"HTTP {resp.status} sur {urlparse(url).netloc}")
            for _ in range(scrolls):
                try:
                    page.wait_for_load_state("networkidle", timeout=6_000)
                except Exception:           # noqa: BLE001 - certaines pages ne se calment jamais
                    pass
                page.mouse.wheel(0, 5000)
                page.wait_for_timeout(700)
            payloads = []
            for r in responses:
                try:
                    payloads.append(r.json())
                    self.json_urls.append(r.url)
                except Exception:           # noqa: BLE001 - corps vide ou déjà libéré
                    continue
            return page.content(), payloads
        except ScrapeError:
            raise
        except Exception as e:              # noqa: BLE001 - erreurs Playwright variées
            raise ScrapeError(f"navigateur : {str(e).splitlines()[0][:160]}") from e
        finally:
            page.close()


# ------------------------------------------------------------ lecture fiche
# Libellés rencontrés sur les fiches TalentSoft (CACIB, Amundi), SG et HSBC.
_LABELS = {
    "contract": r"(?:Type de contrat|Contrat|Contract type)\s*:?\s*(Stage|Internship|CDI|CDD|VIE|Alternance|Apprentissage)\b",
    "start": r"(?:Date prévue de prise de fonction|Date de prise de fonction|Date de début|Start date)(?: and Duration)?\s*:?\s*([\w/.,: -]{6,40})",
    "duration": r"(?:Durée \(en mois\)|Durée du stage|Durée)\s*:?\s*(\d{1,2}(?:\s*(?:à|-|/)\s*\d{1,2})?\s*mois(?:\s+minimum)?)",
    "location": r"(?:Ville|Localisation|Location)\s*:?\s*([A-ZÉÎ][\w' ,-]{2,40})",
}


def _json_ld(soup: BeautifulSoup) -> dict:
    """Balise schema.org/JobPosting, présente sur la plupart des portails."""
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(tag.string or "")
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for it in items:
            if isinstance(it, dict) and "JobPosting" in str(it.get("@type")):
                return it
    return {}


def parse_detail(o: Offer, page: str) -> Offer:
    soup = BeautifulSoup(page, "html.parser")
    ld = _json_ld(soup)
    heading = soup.find("h1")
    heading_text = heading.get_text(" ", strip=True) if heading else ""
    for t in soup(["script", "style", "noscript", "nav", "header", "footer", "form"]):
        t.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    text = re.sub(r"\s+", " ", main.get_text(" ")).strip()
    if ld:
        o.title = html_to_text(str(ld.get("title") or "")) or o.title
        if not o.location:
            loc = ld.get("jobLocation") or {}
            o.location = " ".join(re.findall(
                r'"(?:addressLocality|addressRegion|addressCountry)": "([^"]+)"',
                json.dumps(loc, ensure_ascii=False)))
        desc = html_to_text(str(ld.get("description") or ""))
        text = desc if len(desc) > len(text) else f"{text} {desc}"
    o.title = o.title or heading_text
    for name, rx in _LABELS.items():
        m = re.search(rx, text)
        if m and not getattr(o, name):
            setattr(o, name, m[1].strip())
    o.description = text[:20_000]
    return o


def fetch_detail(o: Offer, src: dict, ctx: Context) -> Offer:
    """Fiche en HTTP simple, puis navigateur si la page est vide ou refusée et que la source le prévoit."""
    err = None
    try:
        parse_detail(o, ctx.request("GET", o.url).text)
    except ScrapeError as e:
        err = e
    if len(o.description) >= 400:
        return o
    if src["engine"] == "browser":
        return parse_detail(o, ctx.render(o.url, scrolls=1)[0])
    if err:
        raise err
    return o


def check_readable(page: str) -> None:
    """Signale une page de contrôle anti-robot au lieu de la prendre pour « zéro offre »."""
    if len(page) < 60_000 and re.search(
            r"captcha|access denied|are you a (?:human|robot)|verify you are human|pardon our interruption",
            norm(page)):
        raise ScrapeError("page anti-robot")
