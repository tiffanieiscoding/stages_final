"""Moteur « html » : listes rendues côté serveur, paginées ({page}) ou décalées ({offset})."""
from __future__ import annotations

import re
from urllib.parse import unquote, urldefrag, urljoin

from bs4 import BeautifulSoup

from ..models import Offer, ScrapeError
from .base import Context, check_readable, fetch_detail  # noqa: F401 (fetch_detail réexporté)

_GENERIC = re.compile(r"^(?:voir|lire|en savoir|postuler|apply|read|view|see|learn|details?|d[ée]couvrir)\b|^$", re.I)


def extract_links(page: str, base: str, src: dict, bank: str) -> list[Offer]:
    """Tous les liens d'offres d'une page, avec le texte de leur « carte »."""
    soup = BeautifulSoup(page, "html.parser")
    rx = re.compile(src["link"])
    offers: dict[str, Offer] = {}
    for a in soup.find_all("a", href=True):
        url = urldefrag(urljoin(base, a["href"]))[0]
        m = rx.search(url) or rx.search(urljoin(base, a["href"]))
        if not m:
            continue
        ref = unquote(m["ref"])
        title = a.get_text(" ", strip=True) or a.get("title", "")
        # Remonte tant que le bloc ne contient que cette offre : c'est la carte.
        node = a
        for parent in a.parents:
            if parent.name in (None, "body", "html", "main"):
                break
            refs = {x["ref"] for l in parent.find_all("a", href=True)
                    if (x := rx.search(urljoin(base, l["href"])))}
            if len(refs) > 1:
                break
            node = parent
        card = re.sub(r"\s+", " ", node.get_text(" ")).strip()[:500]
        if _GENERIC.search(title):
            h = node.find(["h2", "h3", "h4"])
            title = h.get_text(" ", strip=True) if h else ""
        elif (h := a.find(["h2", "h3", "h4"])):
            title = h.get_text(" ", strip=True)
        known = offers.get(ref)
        if known:
            known.title = known.title or title
            continue
        offers[ref] = Offer(bank, ref, title[:250], url, src["name"], card=card,
                            location=src.get("location", ""), contract=src.get("contract", ""))
    return list(offers.values())


def list_offers(src: dict, bank: str, ctx: Context) -> list[Offer]:
    last: Exception | None = None
    for template in src["urls"]:                      # URL alternatives : la première qui répond gagne
        offers: dict[str, Offer] = {}
        paged = "{page}" in template or "{offset}" in template
        try:
            for i in range(src.get("max_pages", 1) if paged else 1):
                url = template.replace("{page}", str(i + 1)).replace(
                    "{offset}", str(i * src.get("page_size", 25)))
                r = ctx.request("GET", url)
                check_readable(r.text)
                new = [o for o in extract_links(r.text, str(r.url), src, bank) if o.ref not in offers]
                if not new:
                    break                              # page vide ou répétée : fin de liste
                offers.update({o.ref: o for o in new})
        except ScrapeError as e:
            last = e
        if offers:
            return list(offers.values())              # on garde les pages déjà lues
    if last:
        raise last
    return []
