"""Normalisation de texte, extraction des dates et des durées (FR + EN)."""
from __future__ import annotations

import html
import re
import unicodedata

from bs4 import BeautifulSoup

YearMonth = tuple[int, int]


def strip_accents(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    for a, b in (("–", "-"), ("—", "-"), ("‑", "-"), ("’", "'"), ("​", "")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()


def norm(s: str) -> str:
    """minuscules, sans accents, espaces et tirets unifiés."""
    return strip_accents(s).lower()


def html_to_text(raw: str) -> str:
    if "&lt;" in raw:
        raw = html.unescape(raw)
    return re.sub(r"\s+", " ", BeautifulSoup(raw, "html.parser").get_text(" ")).strip()


# --------------------------------------------------------------------- dates
_MONTHS = [
    (1, "january|janvier|janv|jan"), (2, "february|fevrier|fevr|feb"), (3, "march|mars|mar"),
    (4, "april|avril|apr|avr"), (5, "may|mai"), (6, "june|juin|jun"),
    (7, "july|juillet|juil|jul"), (8, "august|aout|aug"), (9, "september|septembre|sept|sep"),
    (10, "october|octobre|oct"), (11, "november|novembre|nov"), (12, "december|decembre|dec"),
]
_MONTH_NUM = {name: num for num, names in _MONTHS for name in names.split("|")}
_M = r"(?:" + "|".join(sorted(_MONTH_NUM, key=len, reverse=True)) + r")\b\.?"
_LIST_SEP = r"\s*(?:/|,|\bor\b|\bou\b|\band\b|\bet\b|&)\s*"       # plusieurs débuts possibles
_RANGE_SEP = r"\s*(?:-|\bto\b|\bau?\b|\buntil\b|\bthrough\b)\s*"  # début -> fin

_RE_MONTHS = re.compile(
    rf"\b(?P<months>{_M}(?:(?:{_LIST_SEP}|{_RANGE_SEP}){_M})*)"
    rf"(?:\s+\d{{1,2}}(?:st|nd|rd|th)?)?,?\s*(?:of\s+)?(?P<year>20\d\d)\b")
_RE_DMY = re.compile(r"(?<![\d/.])\d{1,2}[/.](?P<m>\d{1,2})[/.](?P<y>20\d\d)\b")
_RE_YMD = re.compile(r"\b(?P<y>20\d\d)[-/](?P<m>\d{1,2})[-/]\d{1,2}\b")
_RE_MY = re.compile(r"(?<![\d/.])(?P<m>0?[1-9]|1[0-2])/(?P<y>20\d\d)\b")
_PERIODS = [
    (r"(?:h1|s1|first half|1er semestre|premier semestre)", range(1, 7)),
    (r"(?:h2|s2|second half|2(?:e|eme|nd)? semestre|second semestre)", range(7, 13)),
    (r"(?:q1|t1)", range(1, 4)), (r"(?:q2|t2)", range(4, 7)),
    (r"(?:q3|t3)", range(7, 10)), (r"(?:q4|t4)", range(10, 13)),
]


def _months_in(chunk: str) -> list[int]:
    """'july/september' -> [7, 9] ; 'july - december' -> [7] (c'est une période)."""
    out, after_range = [], False
    for tok in re.finditer(rf"(?P<m>{_M})|(?P<r>{_RANGE_SEP})|(?P<l>{_LIST_SEP})", chunk):
        if tok["m"]:
            if not after_range:
                out.append(_MONTH_NUM[tok["m"].rstrip(".")])
            after_range = False
        elif tok["r"]:
            after_range = True
    return out


def find_dates(text: str) -> list[tuple[int, int, set[YearMonth]]]:
    """Liste de (position début, position fin, {(année, mois), ...}) ; texte normalisé."""
    hits: list[tuple[int, int, set[YearMonth]]] = []
    for m in _RE_MONTHS.finditer(text):
        hits.append((m.start(), m.end(), {(int(m["year"]), k) for k in _months_in(m["months"])}))
    for rx in (_RE_DMY, _RE_YMD, _RE_MY):
        for m in rx.finditer(text):
            if 1 <= int(m["m"]) <= 12:
                hits.append((m.start(), m.end(), {(int(m["y"]), int(m["m"]))}))
    for label, months in _PERIODS:
        for m in re.finditer(rf"\b{label}[\s-]*(?:of\s+|de\s+)?(20\d\d)\b", text):
            hits.append((m.start(), m.end(), {(int(m[1]), k) for k in months}))
    hits.sort(key=lambda h: h[0])
    # "July 2027 to December 2027" : la 2e date est une fin, pas un début.
    out: list[tuple[int, int, set[YearMonth]]] = []
    prev_end = None
    for h in hits:
        is_end = prev_end is not None and re.fullmatch(_RANGE_SEP, text[prev_end:h[0]] or "x")
        if not is_end:
            out.append(h)
        prev_end = h[1]
    return out


def bare_months(text: str) -> set[int]:
    """Mois cités sans année, pour un titre tel que '2027 Off-Cycle - July'."""
    out: set[int] = set()
    names = {n for n in _MONTH_NUM if len(n) > 3 or n == "mai"}
    rx = r"\b(?:" + "|".join(sorted(names, key=len, reverse=True)) + r")\b"
    for m in re.finditer(rf"{rx}(?:(?:{_LIST_SEP}|{_RANGE_SEP}){rx})*", text):
        out.update(_months_in(m[0]))
    return out


# -------------------------------------------------------------------- durées
_WORDS = {"three": "3", "six": "6", "trois": "3", "four": "4", "quatre": "4",
          "twelve": "12", "douze": "12"}
_RE_DUR = re.compile(
    r"\b(\d{1,2})(?:\s*(?:-|/|to|a|or|ou)\s*(\d{1,2}))?[\s-]*(?:mois|months?)\b(?P<after>.{0,25})")


def find_durations(text: str) -> list[tuple[int, int, int]]:
    """Liste de (position, min, max) en mois."""
    t = re.sub(r"\b(" + "|".join(_WORDS) + r")\b", lambda m: _WORDS[m[1]], text)
    out = []
    for m in _RE_DUR.finditer(t):
        if re.match(r"\s*(?:d'|of |de )?(?:experience|from|after|before|apres|avant)", m["after"]):
            continue
        lo = int(m[1])
        out.append((m.start(), lo, int(m[2] or lo)))
    return out


def duration_context(text: str) -> list[tuple[int, int]]:
    """Durées explicitement rattachées au stage."""
    t = re.sub(r"\b(" + "|".join(_WORDS) + r")\b", lambda m: _WORDS[m[1]], text)
    res = []
    for pos, lo, hi in find_durations(text):
        around = t[max(0, pos - 45):pos + 40]
        if re.search(r"\b(stage|stagiaire|intern(?:ship)?s?|off-cycle|duree|duration|period)\b", around):
            res.append((lo, hi))
    return res
