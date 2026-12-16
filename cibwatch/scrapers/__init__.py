"""Registre des moteurs. Un moteur expose list_offers(src, bank, ctx) et fetch_detail(offer, src, ctx)."""
from . import browser, html, sitemap, workday

ENGINES = {"workday": workday, "html": html, "browser": browser, "sitemap": sitemap}
