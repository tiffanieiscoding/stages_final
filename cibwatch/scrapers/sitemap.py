"""Moteur « sitemap » : URLs d'offres déclarées dans sitemap.xml (secours)."""
from __future__ import annotations

import re

from ..models import Offer
from .base import Context, fetch_detail  # noqa: F401


def list_offers(src: dict, bank: str, ctx: Context) -> list[Offer]:
    todo, seen, offers = list(src["urls"]), set(), {}
    while todo and len(seen) < 25:
        url = todo.pop(0)
        if url in seen:
            continue
        seen.add(url)
        for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", ctx.request("GET", url).text):
            loc = loc.replace("&amp;", "&")
            m = re.search(src["link"], loc)
            if m:
                offers[m["ref"]] = Offer(bank, m["ref"], "", loc, src["name"])
            elif re.search(r"sitemap.*(?:\.xml|page=\d+)", loc):
                todo.append(loc)
    # Les plus récentes d'abord : les identifiants numériques sont croissants.
    return sorted(offers.values(), key=lambda o: int(re.sub(r"\D", "", o.ref) or 0), reverse=True)
