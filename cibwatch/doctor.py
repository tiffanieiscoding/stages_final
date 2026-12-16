"""Diagnostic : teste chaque source depuis la machine courante et repère l'ATS réel.

Le rapport (doctor-report.md) contient de quoi corriger banks.yaml.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from .runner import load_config
from .scrapers import ENGINES
from .scrapers.base import Context

ATS = re.compile(
    r"https?://[\w.-]*(?:myworkdayjobs\.com|smartrecruiters\.com|taleo\.net|avature\.net|tal\.net|"
    r"successfactors\.(?:com|eu)|talent-soft\.com|brassring\.com|oraclecloud\.com|greenhouse\.io|"
    r"lever\.co|icims\.com|eightfold\.ai|beesite\.de)[^\s\"'<>\\]{0,120}")
NOISE = re.compile(r"cookie|consent|onetrust|analytics|didomi|gtm|segment|sentry|linkedin|facebook", re.I)


def doctor(only: list[str] | None = None, use_browser: bool = True) -> str:
    banks, flt = load_config()
    lines = ["# Diagnostic des sources", "", "| Banque | Source | Moteur | Offres | Après préfiltre | État |",
             "|---|---|---|---|---|---|"]
    notes: list[str] = []
    for key, bank in banks.items():
        if only and key not in only:
            continue
        for src in bank["sources"]:
            with Context() as ctx:
                offers, state = [], "✅"
                try:
                    offers = ENGINES[src["engine"]].list_offers(src, key, ctx)
                    state = "✅" if offers else "⚠️ 0 offre"
                except Exception as e:                      # noqa: BLE001 - c'est un diagnostic
                    state = f"❌ {str(e)[:120]}"
                kept = [o for o in offers if not flt.prefilter(o, src.get("card_has_location", False))]
                row = f"| {bank['name']} | {src['name']} | {src['engine']} | {len(offers)} | {len(kept)} | {state} |"
                lines.append(row)
                print(row, flush=True)
                notes.append(f"\n### {key} / {src['name']}")
                notes += [f"- `{o.ref}` {o.title or '(titre lu sur la fiche)'} : {o.url}" for o in (kept or offers)[:3]]
                if not offers and use_browser and src["engine"] != "workday":
                    for url in src["urls"][:2]:
                        url = url.replace("{page}", "1").replace("{offset}", "0")
                        try:
                            page, _ = ctx.render(url)
                            links = sorted(set(ATS.findall(page)))[:8]
                            hrefs = sorted({h for h in re.findall(r'href="([^"#]+)"', page)
                                            if re.search(r"job|offre|stage|career|emploi|opp/", h)})[:15]
                            notes.append(f"- {url} rendu : {len(page)} caractères")
                            notes += [f"  - ATS repéré : {x}" for x in links] + [f"  - lien : {x}" for x in hrefs]
                        except Exception as e:              # noqa: BLE001
                            notes.append(f"- {url} : {str(e)[:150]}")
                notes += [f"  - XHR JSON : {u[:200]}" for u in dict.fromkeys(ctx.json_urls) if not NOISE.search(u)][:10]
    report = "\n".join(lines + ["", "## Détails"] + notes) + "\n"
    Path("doctor-report.md").write_text(report, "utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(report)
    return report
