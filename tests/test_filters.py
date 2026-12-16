"""Cas tirés d'intitulés réels vus en 2026."""
import pytest

from cibwatch.models import Offer
from cibwatch.runner import load_config

_, F = load_config()


def mk(title, desc="", **kw):
    kw.setdefault("location", "Paris, France")
    return Offer("x", "1", title, "http://x", "s", description=desc, **kw)


KEEP = [
    ("July 2027 - Internship - Lazard Investment Banking Intern (Central Eastern Europe Team) - Paris",
     "The internship position is available for 6 months from July 2027", True),
    ("Investment Banking H2-2027 Off-Cycle Analyst - Paris", "Mergers and Acquisitions, Leveraged Finance", True),
    ("July/September 2027 - M&A Internship - Generalist team - Paris", "", True),
    ("Banking Off Cycle Internship Programme 2027 Paris",
     "Off-Cycle Internship for 3-6 months. longer exposure compared to a summer internship", False),
    ("Banking, Corporate Banking, Placement Analyst Internship, Paris - France 2027", "", False),
    ("Stage - 6 mois - Origination & advisory Finance durable F/H", "stages de 6 mois à pourvoir en juillet 2027", True),
    ("Analyste Financements Structurés Immobiliers – H/F", "Ce stage est à pourvoir en Juillet 2027 pour une durée de 6 mois.", True),
    ("Deutsche Bank Internship Programme - IBCM: M&A - Paris", "for 6 months (July 2027 to December 2027)", True),
    ("2027 | EMEA | Paris | Investment Banking | Seasonal/Off Cycle Internship, July - August", "", True),
    ("Stage Coverage Corporate", "stage de 6 mois à compter du 01/07/2027", True),
    ("M&A Intern", "Apply by Jan 11, 2027. Graduation between January 2028 and December 2029. Six-month internship", False),
]
DROP = [
    ("January 2027 - M&A Internship - FIG - Paris", "", {}, "début"),
    ("Stage M&A Large Cap Mars 2027 – M&A Analyst Intern – H/F", "", {}, "début"),
    ("Investment Banking H1-2027 Off-Cycle Analyst - Paris", "", {}, "début"),
    ("Stage - Analyste M&A", "stage de 6 mois à partir de janvier 2027", {}, "début"),
    ("GCIB Credit 2027 Summer Analyst - Paris", "", {}, "contrat"),
    ("Banking, Corporate Banking, Full Time Analyst, Paris - France, 2027", "", {}, "contrat"),
    ("M&A Analyst VIE", "", {}, "contrat"),
    ("Alternance Chargé d'affaires Corporate Banking", "", {}, "alternance"),
    ("Corporate Banking Intern", "10-week internship", {}, "8-10"),
    ("Trade & Working Capital internship", "Duration: 12 months", {}, "durée"),
    ("Stage 6 mois PMO - Gestion portefeuille projets IT", "", {}, "métier"),
    ("Stage Audit interne CIB", "", {}, "métier"),
    ("Stage Juriste M&A", "", {}, "métier"),
    ("Stage Gestionnaire Middle Office Financement", "", {}, "métier"),
    ("Stage Assistant marketing digital", "", {}, "métier"),
    ("Stage Strategy & Governance", "juillet 2027", {}, "hors périmètre"),
    ("M&A Intern July 2027", "", {"location": "Madrid, Spain"}, "hors Île"),
    ("M&A Analyst", "Mergers and leveraged finance", {}, "pas un stage"),
    ("M&A off-cycle internship 2026", "", {}, "millésime"),
]


@pytest.mark.parametrize("title,desc,confirmed", KEEP)
def test_keep(title, desc, confirmed):
    o = mk(title, desc)
    assert F.prefilter(o, True) == ""
    v = F.evaluate(o)
    assert v.ok, v.reason
    assert v.confirmed is confirmed, v.start
    assert v.keywords


@pytest.mark.parametrize("title,desc,kw,why", DROP)
def test_drop(title, desc, kw, why):
    v = F.evaluate(mk(title, desc, **kw))
    assert not v.ok and why in v.reason, v


def test_structured_start_field_wins():
    assert not F.evaluate(mk("Analyste M&A", contract="Stage", start="04/01/2027")).ok
    assert F.evaluate(mk("Analyste M&A", contract="Stage", start="05/07/2027")).confirmed


def test_contract_only_on_detail_page():
    assert F.evaluate(mk("Analyste ECA Financing", "Type de contrat Stage. Durée 6 mois", start="01/07/2027")).ok


def test_incidental_date_does_not_reject():
    """Un entretien en janvier n'est pas une date de début."""
    v = F.evaluate(mk("M&A Off-Cycle Internship 2027", "Interviews will take place in January 2027."))
    assert v.ok and not v.confirmed
