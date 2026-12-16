"""Orchestration : une banque qui échoue n'affecte jamais les autres."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml

from . import notify
from .filters import Filters, Verdict
from .models import Offer, ScrapeError
from .scrapers import ENGINES
from .scrapers.base import Context
from .store import Store, load, save

log = logging.getLogger("cibwatch")
ROOT = Path(__file__).resolve().parent.parent
MAX_DETAILS = 60        # fiches ouvertes par banque et par passage ; le reste attend le suivant
FAIL_ALERT = 3          # alerte technique après N échecs d'affilée


@dataclass
class BankResult:
    key: str
    listed: int = 0
    results: list[tuple[Offer, Verdict]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def load_config(root: Path = ROOT) -> tuple[dict, Filters]:
    banks = yaml.safe_load((root / "config/banks.yaml").read_text("utf-8"))
    return banks, Filters(yaml.safe_load((root / "config/filters.yaml").read_text("utf-8")))


def scrape_bank(key: str, bank: dict, flt: Filters, store: Store,
                make_ctx: Callable[[], Context] = Context) -> BankResult:
    res = BankResult(key)
    budget = MAX_DETAILS
    with make_ctx() as ctx:
        for src in bank["sources"]:
            engine = ENGINES[src["engine"]]
            try:
                offers = engine.list_offers(src, key, ctx)
                if not offers:
                    raise ScrapeError("aucune offre lue (page modifiée ?)")
            except Exception as e:                          # noqa: BLE001 - isolation voulue
                if not isinstance(e, ScrapeError):
                    log.exception("%s/%s : erreur inattendue", key, src["name"])
                res.errors.append(f"{src['name']} : {e}")
                continue
            res.listed += len(offers)
            for o in offers:
                if store.known(o) or flt.prefilter(o, src.get("card_has_location", False)):
                    continue
                if budget <= 0:
                    log.info("%s : quota de fiches atteint, suite au prochain passage", key)
                    break
                budget -= 1
                try:
                    o = engine.fetch_detail(o, src, ctx)
                    if len(o.description) < 100:
                        raise ScrapeError("fiche vide")
                except Exception as e:                      # noqa: BLE001
                    log.warning("%s : fiche %s illisible (%s)", key, o.ref, e)
                    continue                                # non enregistrée : réessai au prochain passage
                res.results.append((o, flt.evaluate(o, bank.get("extra_keywords"))))
            if bank.get("strategy") != "all":
                break
    return res


def update_health(health: dict, results: list[BankResult]) -> list[str]:
    """Compte les échecs consécutifs (plafonnés, pour ne pas committer à chaque heure)."""
    alerts = []
    for r in results:
        prev = health.get(r.key, {}).get("failures", 0)
        if r.listed:
            if prev >= FAIL_ALERT:
                alerts.append(f"✅ **{r.key}** fonctionne à nouveau")
            health.pop(r.key, None)
        else:
            count = min(prev + 1, FAIL_ALERT)
            if count == FAIL_ALERT > prev:
                alerts.append(f"⚠️ **{r.key}** : {' | '.join(r.errors)[:300]}")
            health[r.key] = {"failures": count, "errors": r.errors}
    return alerts


def run(webhook: str = "", only: list[str] | None = None, dry_run: bool = False,
        root: Path = ROOT, make_ctx: Callable[[], Context] = Context, client=None) -> int:
    banks, flt = load_config(root)
    unknown = set(only or []) - set(banks)
    if unknown:
        raise SystemExit(f"Banque inconnue : {', '.join(unknown)}. Choix : {', '.join(banks)}")
    selected = {k: b for k, b in banks.items() if not only or k in only}
    store = Store(root / "data/offers.json", flt.version)
    health = load(root / "data/health.json")

    def job(item):
        try:
            return scrape_bank(*item, flt, store, make_ctx)
        except Exception as e:                              # noqa: BLE001 - dernier filet
            log.exception("%s : échec global", item[0])
            return BankResult(item[0], errors=[str(e)])

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(job, selected.items()))

    for r in results:
        for o, v in r.results:
            store.add(o, v)
        kept = sum(v.ok for _, v in r.results)
        log.info("%-16s %4d lues | %3d fiches | %2d retenues%s", r.key, r.listed, len(r.results), kept,
                 f" | {' ; '.join(r.errors)}" if r.errors else "")
    alerts = update_health(health, results)
    pending = store.pending()

    if dry_run:
        for _, p in pending:
            print(f"- [{banks[p['bank']]['name']}] {p['title']} | début : {p['start']} | "
                  f"{', '.join(p['keywords'])}\n  {p['url']}")
        print(f"{len(pending)} offre(s). Rien n'a été envoyé ni enregistré.")
    else:
        # Enregistré avant l'envoi, puis après chaque lot accepté : pas de perte, pas de doublon.
        store.save()
        save(root / "data/health.json", health)
        if webhook:
            def sent(uids):
                store.mark_sent(uids)
                store.save()
            notify.send_offers(webhook, pending, banks, sent, client)
            if alerts:
                notify.send_text(webhook, "État des sources", "\n".join(alerts), client)
        elif pending:
            log.warning("DISCORD_WEBHOOK_URL absent : %d offre(s) en attente", len(pending))
    return 0 if any(r.listed for r in results) else 1
