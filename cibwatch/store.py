"""Persistance JSON versionnée par Git : diffs lisibles, aucun binaire dans l'historique."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .filters import Verdict
from .models import Offer
from .text import norm


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load(path: Path) -> dict:
    # Un fichier corrompu doit lever une erreur : repartir de zéro renverrait toutes les alertes.
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", "utf-8")
    os.replace(tmp, path)


class Store:
    def __init__(self, path: Path, filters_version: str):
        self.path, self.version = path, filters_version
        self.rows: dict[str, dict] = load(path)

    def known(self, o: Offer) -> bool:
        """Déjà traitée ? Un rejet est réexaminé si les filtres ont changé depuis."""
        row = self.rows.get(o.uid)
        return bool(row) and (row["status"] != "rejected" or row.get("filters") == self.version)

    def twin(self, o: Offer) -> bool:
        """Même banque et même titre déjà retenus via une AUTRE source."""
        t = norm(o.title)
        return any(r["bank"] == o.bank and r["source"] != o.source and r["status"] != "rejected"
                   and norm(r["title"]) == t for r in self.rows.values())

    def add(self, o: Offer, v: Verdict) -> None:
        row = {"bank": o.bank, "source": o.source, "title": o.title, "url": o.url, "detected_at": now()}
        if not v.ok:
            row |= {"status": "rejected", "reason": v.reason, "filters": self.version}
        elif self.twin(o):
            row |= {"status": "duplicate"}
        else:
            row |= {"status": "pending", "location": o.location, "keywords": v.keywords,
                    "start": v.start, "confirmed": v.confirmed}
        self.rows[o.uid] = row

    def pending(self) -> list[tuple[str, dict]]:
        """À notifier, y compris les envois échoués précédemment. Dates confirmées en tête."""
        rows = [(k, r) for k, r in self.rows.items() if r["status"] == "pending"]
        return sorted(rows, key=lambda kr: (not kr[1]["confirmed"], kr[1]["bank"]))

    def mark_sent(self, uids: list[str]) -> None:
        for u in uids:
            self.rows[u] |= {"status": "notified", "notified_at": now()}

    def save(self) -> None:
        save(self.path, self.rows)
