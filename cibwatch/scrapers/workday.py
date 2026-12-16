"""Moteur « workday » : API JSON que la page carrière publique appelle elle-même."""
from __future__ import annotations

from ..models import Offer, ScrapeError
from ..text import html_to_text
from .base import Context

PAGE = 20      # maximum accepté par Workday


def _api(src: dict) -> str:
    return f"{src['host']}/wday/cxs/{src['tenant']}/{src['site']}"


def _json(r):
    try:
        return r.json()
    except ValueError as e:
        raise ScrapeError("Workday : réponse non JSON") from e


def list_offers(src: dict, bank: str, ctx: Context) -> list[Offer]:
    offers: dict[str, Offer] = {}
    for i in range(src.get("max_pages", 10)):
        data = _json(ctx.request("POST", f"{_api(src)}/jobs", json={
            "appliedFacets": src.get("facets", {}), "limit": PAGE, "offset": i * PAGE,
            "searchText": src.get("search", "Paris")}))
        if "jobPostings" not in data:
            raise ScrapeError("Workday : champ jobPostings absent")
        posts = data["jobPostings"]
        for p in posts:
            path = p.get("externalPath")
            if not path:
                continue
            ref = path.rsplit("_", 1)[-1]
            loc = p.get("locationsText") or ""
            offers[ref] = Offer(bank, ref, p.get("title", ""), f"{src['host']}/{src['site']}{path}",
                                src["name"], card=f"{p.get('title', '')} {loc}", location=loc)
        if len(posts) < PAGE:
            break
    return list(offers.values())


def fetch_detail(o: Offer, src: dict, ctx: Context) -> Offer:
    path = o.url.removeprefix(f"{src['host']}/{src['site']}")
    info = _json(ctx.request("GET", _api(src) + path, headers={"Accept": "application/json"})
                 ).get("jobPostingInfo", {})
    o.title = info.get("title") or o.title
    o.location = " ".join([info.get("location") or o.location, *(info.get("additionalLocations") or [])])
    o.description = html_to_text(info.get("jobDescription") or "")[:20_000]
    # info["startDate"] est la date de PUBLICATION chez Workday : volontairement ignorée.
    return o
