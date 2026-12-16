"""Alertes Discord (webhook, embeds)."""
from __future__ import annotations

import logging
import time

import httpx

log = logging.getLogger("cibwatch")
BATCH = 5       # Discord : 10 embeds et 6000 caractères maximum par message


def embed(row: dict, bank: dict) -> dict:
    badge = "🎯" if row["confirmed"] else "🔎"
    return {
        "title": f"{badge} {row['title']}"[:256],
        "url": row["url"],
        "color": bank.get("color", 0x5865F2),
        "author": {"name": bank["name"]},
        "fields": [
            {"name": "Début", "value": row["start"][:200] or "?", "inline": True},
            {"name": "Lieu", "value": (row.get("location") or "Paris / IDF")[:100], "inline": True},
            {"name": "Mots-clés", "value": " · ".join(row["keywords"][:8])[:500] or "?", "inline": False},
            {"name": "Lien direct", "value": row["url"][:1000], "inline": False},
        ],
        "footer": {"text": "Date confirmée" if row["confirmed"] else "Date de début à vérifier sur la fiche"},
        "timestamp": row["detected_at"],
    }


def post(webhook: str, payload: dict, client: httpx.Client) -> bool:
    payload = {"username": "Veille Stages CIB", "allowed_mentions": {"parse": []}, **payload}
    for attempt in range(4):
        try:
            r = client.post(webhook, json=payload)
        except httpx.HTTPError as e:
            log.warning("Discord injoignable (%s)", type(e).__name__)   # jamais l'URL : c'est un secret
            time.sleep(2 ** attempt)
            continue
        if r.status_code < 300:
            return True
        if r.status_code == 429:
            time.sleep(float(r.headers.get("retry-after", 2)) + 0.5)
        elif r.status_code >= 500:
            time.sleep(2 ** attempt)
        else:
            log.error("Discord refuse le message : HTTP %s %s", r.status_code, r.text[:200])
            return False
    return False


def send_offers(webhook: str, rows: list[tuple[str, dict]], banks: dict, on_sent,
                client: httpx.Client | None = None) -> None:
    """Envoie par lots ; on_sent(uids) n'est appelé que pour les lots acceptés."""
    client = client or httpx.Client(timeout=20)
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        n = len(chunk)
        ok = post(webhook, {"content": f"**{n} nouvelle{'s' * (n > 1)} offre{'s' * (n > 1)} de stage CIB**",
                            "embeds": [embed(r, banks[r["bank"]]) for _, r in chunk]}, client)
        if ok:
            on_sent([u for u, _ in chunk])


def send_text(webhook: str, title: str, text: str, client: httpx.Client | None = None) -> bool:
    return post(webhook, {"embeds": [{"title": title, "description": text[:3500], "color": 0xF0A500}]},
                client or httpx.Client(timeout=20))
