"""Moteur « browser » : Playwright, pour les portails dont la liste arrive en JavaScript.

On combine les liens présents dans le DOM et les offres trouvées dans les XHR JSON de la page.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from ..models import Offer, ScrapeError
from .base import Context, check_readable, fetch_detail  # noqa: F401
from .html import extract_links

_TITLE = ("title", "jobtitle", "postingtitle", "job_title", "name", "label")
_URL = ("url", "joburl", "link", "applyurl", "detailurl", "jcrurl", "externalpath", "resulturl")
_LOC = ("location", "city", "locationname", "joblocation", "primarylocation", "ville")


def harvest(data, base: str, src: dict, bank: str, depth: int = 0) -> list[Offer]:
    """Parcourt un JSON quelconque : tout objet avec un titre et un lien d'offre est une offre."""
    if depth > 12:
        return []
    out: list[Offer] = []
    if isinstance(data, list):
        for x in data:
            out += harvest(x, base, src, bank, depth + 1)
    elif isinstance(data, dict):
        low = {str(k).lower(): v for k, v in data.items()}
        # BrassRing (UBS) : {"Questions": [{"QuestionName": "jobtitle", "Value": ...}], "Link": ...}
        if isinstance(low.get("questions"), list):
            low.update({str(q.get("QuestionName", "")).lower(): q.get("Value")
                        for q in low["questions"] if isinstance(q, dict)})
        pick = lambda keys: next((low[k] for k in keys if isinstance(low.get(k), str) and low[k]), "")
        title, link = pick(_TITLE), pick(_URL)
        m = re.search(src["link"], urljoin(base, link)) if link else None
        if title and m:
            loc = pick(_LOC)
            out.append(Offer(bank, m["ref"], title[:250], urljoin(base, link), src["name"],
                             card=f"{title} {loc}", location=loc))
        else:
            for v in data.values():
                if isinstance(v, (list, dict)):
                    out += harvest(v, base, src, bank, depth + 1)
    return out


def list_offers(src: dict, bank: str, ctx: Context) -> list[Offer]:
    offers: dict[str, Offer] = {}
    last: Exception | None = None
    for url in src["urls"]:
        try:
            page, payloads = ctx.render(url)
            found = harvest(payloads, url, src, bank) + extract_links(page, url, src, bank)
            if not found:
                check_readable(page)
            for o in found:
                offers.setdefault(o.ref, o)
        except ScrapeError as e:
            last = e
    if not offers and last:
        raise last
    return list(offers.values())
