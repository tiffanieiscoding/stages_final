"""Filtrage : lieu, contrat, durée, date de début, métier.

Deux passes :
  prefilter() -> sur la liste seule, écarte l'évident sans ouvrir la fiche ;
  evaluate()  -> sur la fiche complète, rend le verdict final.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

from .models import Offer
from .text import (bare_months, duration_context, find_dates, find_durations, norm,
                   strip_accents)

START_CTX = re.compile(
    r"(start|begin|debut|commenc|from|a partir|a compter|pourvoir|prise de fonction|"
    r"intake|entree|available|disponible|seeking|recherch|months?|mois|des)\W*(?:\w+\W+){0,4}$")
NOT_START_CTX = re.compile(
    r"(apply by|deadline|closing|cloture|avant le|before|graduat|diplom|publi|parution|posted|"
    r"listed|mise a jour|update|live|limite|en ligne|jusqu'au|expected|full[- ]time in|penultimate)"
    r"[^.]{0,45}$")


@dataclass
class Verdict:
    ok: bool
    reason: str = ""                                   # motif de rejet
    keywords: list[str] = field(default_factory=list)  # métiers détectés
    start: str = ""                                    # libellé affiché dans l'alerte
    confirmed: bool = False                            # date cible explicitement trouvée


class Filters:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.version = hashlib.sha1(
            json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:10]
        rx = lambda pats, flags=0: re.compile("|".join(f"(?:{p})" for p in pats), flags)
        self.loc = rx(cfg["location"]["include"])
        self.loc_ex = rx(cfg["location"]["exclude"])
        c = cfg["contract"]
        self.c_in, self.c_hard, self.c_soft = rx(c["include"]), rx(c["exclude"]), rx(c["exclude_unless_internship"])
        self.c_raw = rx(c["exclude_case_sensitive"])
        self.offcycle = re.compile(r"off[- ]?cycle")
        self.include = {k: re.compile(v) for k, v in cfg["domain"]["include"].items()}
        self.d_ex = rx(cfg["domain"]["exclude_title"])
        self.d_raw = rx(cfg["domain"]["exclude_title_case_sensitive"])
        self.months = set(cfg["start"]["months"])
        self.year = cfg["start"]["year"]
        self.target = {(self.year, m) for m in self.months}
        self.exact = (self.year, cfg["start"]["ideal_month"])
        self.duration = cfg["duration_months"]

    # --------------------------------------------------------------- briques
    def _contract(self, o: Offer, final: bool) -> str:
        head = norm(f"{o.title} | {o.contract} | {o.card}")
        raw = strip_accents(f"{o.title} | {o.contract} | {o.card}")
        if self.c_raw.search(raw):
            return "contrat exclu (VIE/CDI/CDD)"
        hard = self.c_hard.search(head)
        if hard and not ("summer" in hard[0] and self.offcycle.search(norm(o.title))):
            return f"contrat exclu ({hard[0]})"
        is_intern = bool(self.c_in.search(head))
        if not is_intern and self.c_soft.search(head):
            return "alternance"
        if not final or is_intern:
            return ""
        desc = norm(o.description)
        if re.search(r"type de contrat\W+stage\b|stage de \d|internship|convention de stage|\bce stage\b", desc):
            return ""
        return "pas un stage"

    def _title_domain(self, o: Offer) -> str:
        hit = self.d_ex.search(norm(o.title)) or self.d_raw.search(strip_accents(o.title))
        return f"métier exclu ({hit[0].strip()})" if hit else ""

    def _keywords(self, text: str, extra: dict | None) -> list[str]:
        found = [k for k, rx in self.include.items() if rx.search(text)]
        found += [k for k, p in (extra or {}).items() if re.search(p, text) and k not in found]
        return found

    def _start(self, o: Offer) -> tuple[str, str, bool]:
        """-> (motif de rejet, libellé, confirmé)."""
        title, field_, desc = norm(o.title), norm(o.start), norm(o.description)

        def judge(dates: set) -> tuple[str, str, bool]:
            fmt = ", ".join(f"{m:02d}/{y}" for y, m in sorted(dates)[:6])
            if not dates & self.target:
                return f"début {fmt}", "", False
            label = "juillet 2027" if self.exact in dates and len(dates) <= 3 else "S2 2027"
            return "", f"{label} ({fmt})" if len(dates) <= 3 else label, True

        # 1. Titre, puis champ structuré : les plus fiables.
        in_title = set().union(*(d for _, _, d in find_dates(title))) if find_dates(title) else set()
        years = {int(y) for y in re.findall(r"\b(20[2-3]\d)\b", title)}
        if not in_title and years:
            in_title = {(y, m) for y in years for m in bare_months(title)}
        if in_title:
            return judge(in_title)
        in_field = [d for _, _, d in find_dates(field_)]
        if in_field:
            return judge(set().union(*in_field))

        # 2. Description : seulement les dates introduites par « à partir de », « start »...
        ctx, anywhere = set(), set()
        for pos, _, dates in find_dates(desc):
            before = desc[max(0, pos - 70):pos]
            if NOT_START_CTX.search(before):
                continue
            anywhere |= dates
            if START_CTX.search(before):
                ctx |= dates
        if ctx:
            return judge(ctx)
        if anywhere & self.target:
            return "", "S2 2027 évoqué, à vérifier", False

        # 3. Pas de date : l'année du titre tranche si elle est présente.
        if years and self.year not in years:
            return f"millésime {sorted(years)}", "", False
        if not self.cfg["start"]["alert_when_unknown"]:
            return "date de début inconnue", "", False
        return "", f"{self.year}, mois à vérifier" if years else "non précisée, à vérifier", False

    def _duration(self, o: Offer) -> str:
        head = [(lo, hi) for _, lo, hi in find_durations(norm(f"{o.title} | {o.duration}"))]
        if norm(o.duration).isdigit():
            head.append((int(o.duration), int(o.duration)))
        found = head or duration_context(norm(o.description))
        if found and not any(lo <= self.duration <= hi or "minimum" in norm(o.duration) for lo, hi in found):
            return f"durée {found[0][0]}-{found[0][1]} mois"
        if not self.offcycle.search(norm(o.title)) and not found and re.search(
                r"\b(?:8|9|10|eight|nine|ten|huit|neuf|dix)[\s-]*(?:weeks?|semaines)\b",
                norm(f"{o.duration} {o.description}")):
            return "stage de 8-10 semaines"
        return ""

    # ---------------------------------------------------------------- passes
    def prefilter(self, o: Offer, card_has_location: bool = False) -> str:
        """Motif de rejet, ou '' s'il faut ouvrir la fiche."""
        if card_has_location and not self.loc.search(norm(f"{o.title} {o.location} {o.card}")):
            return "hors Île-de-France"
        reason = self._contract(o, final=False) or self._title_domain(o)
        if reason:
            return reason
        if find_dates(norm(o.title)):
            return self._start(o)[0]
        return ""

    def evaluate(self, o: Offer, extra_keywords: dict | None = None) -> Verdict:
        where = norm(f"{o.title} {o.location} {o.card}")
        generic = norm(o.location) in ("", "france") or re.search(r"\d+ (?:locations|lieux)", norm(o.location))
        if not self.loc.search(where) and not (generic and self.loc.search(norm(o.description))):
            return Verdict(False, "hors Île-de-France")
        if self.loc_ex.search(where):
            return Verdict(False, "hors Île-de-France")
        for reason in (self._contract(o, final=True), self._title_domain(o), self._duration(o)):
            if reason:
                return Verdict(False, reason)
        bad_start, label, confirmed = self._start(o)
        if bad_start:
            return Verdict(False, bad_start)
        in_title = self._keywords(norm(o.title), extra_keywords)
        in_desc = self._keywords(norm(o.description), extra_keywords)
        # Un seul mot-clé perdu dans la description ne suffit pas (texte « à propos de la banque »).
        if not in_title and len(in_desc) < self.cfg["domain"]["min_description_keywords"]:
            return Verdict(False, "hors périmètre CIB")
        kws = in_title + [k for k in in_desc if k not in in_title]
        return Verdict(True, "", kws, label, confirmed)
