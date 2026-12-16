"""Ligne de commande : python -m cibwatch {run,doctor,test-discord}"""
from __future__ import annotations

import argparse
import logging
import os
import sys

from . import notify
from .doctor import doctor
from .runner import run


def main() -> int:
    p = argparse.ArgumentParser(prog="cibwatch", description=__doc__)
    p.add_argument("command", choices=["run", "doctor", "test-discord"])
    p.add_argument("--bank", action="append", help="limiter à une banque (répétable)")
    p.add_argument("--dry-run", action="store_true", help="afficher sans envoyer ni enregistrer")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)     # httpx journalise les URL, donc le webhook
    webhook = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    if a.command == "doctor":
        doctor(a.bank)
        return 0
    if a.command == "test-discord":
        if not webhook:
            print("DISCORD_WEBHOOK_URL n'est pas défini")
            return 1
        return 0 if notify.send_text(webhook, "Veille Stages CIB", "Le webhook fonctionne.") else 1
    return run(webhook, a.bank, a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
