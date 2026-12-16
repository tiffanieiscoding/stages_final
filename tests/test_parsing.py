"""Structures constatées sur les portails (TalentSoft, Radancy) et sitemap de secours."""
import httpx

from cibwatch.models import Offer
from cibwatch.runner import load_config
from cibwatch.scrapers import html, sitemap
from cibwatch.scrapers.base import Context, parse_detail

BANKS, F = load_config()


def test_talentsoft_list_and_detail():
    src = BANKS["cacib"]["sources"][0]
    page = ('<ul><li><a href="/offre-de-emploi/emploi-analyste-lbo-h-f_117725.aspx">Analyste LBO H/F</a>'
            '<ul><li>Stage</li><li>Montrouge, France</li></ul></li>'
            '<li><a href="/offre-de-emploi/emploi-sales-h-f_117758.aspx">Sales H/F</a><ul><li>VIE</li><li>Hong Kong</li></ul></li></ul>')
    a, b = html.extract_links(page, "https://jobs.ca-cib.com/offre-de-emploi/liste-offres.aspx", src, "cacib")
    assert a.ref == "117725" and "Montrouge" in a.card and "VIE" not in a.card
    assert F.prefilter(a, True) == "" and F.prefilter(b, True)
    parse_detail(a, "<main><h3>Type de contrat</h3><p>Stage</p><h3>Durée (en mois)</h3><p>6 mois</p>"
                    "<h3>Date prévue de prise de fonction</h3><p>05/07/2027</p><h3>Missions</h3> dette</main>")
    assert (a.contract, a.duration) == ("Stage", "6 mois") and a.start.startswith("05/07/2027")
    assert F.evaluate(a).confirmed


def test_radancy_links():
    src = BANKS["citi"]["sources"][0]
    page = ('<a href="/job/paris/banking-corporate-banking-placement-analyst-internship-paris-france-2027/287/102161051392">'
            '<h2>Banking, Corporate Banking, Placement Analyst Internship, Paris - France 2027</h2><span>Paris</span></a>')
    o = html.extract_links(page, "https://jobs.citi.com/x", src, "citi")[0]
    assert o.ref == "102161051392" and o.title.endswith("France 2027")


def test_sitemap_index_and_title_from_h1():
    def net(r):
        if r.url.path == "/sitemap.xml":
            return httpx.Response(200, text="<loc>https://careers.societegenerale.com/sitemap.xml?page=1</loc>"
                                  if not r.url.query else "<loc>https://careers.societegenerale.com/en/sg_careers_offers_entity/96915</loc>")
        return httpx.Response(404)
    src = BANKS["societegenerale"]["sources"][1]
    with Context(0, httpx.MockTransport(net)) as ctx:
        o = sitemap.list_offers(src, "societegenerale", ctx)[0]
    assert o.ref == "96915"
    assert parse_detail(Offer("s", "1", "", "u"), "<header><h1>M&amp;A Intern</h1></header>").title == "M&A Intern"
