"""Modèle de données commun à tous les scrapers."""
from __future__ import annotations

from dataclasses import dataclass


class ScrapeError(RuntimeError):
    """Une source n'a pas pu être lue (blocage, HTML modifié, timeout...)."""


@dataclass
class Offer:
    bank: str            # clé de banks.yaml, ex. "bnpparibas"
    ref: str             # identifiant unique de l'offre chez la banque
    title: str
    url: str
    source: str = ""     # nom de la source (utile si plusieurs par banque)
    card: str = ""       # texte brut de la ligne dans la liste
    location: str = ""
    contract: str = ""
    start: str = ""
    duration: str = ""
    description: str = ""

    @property
    def uid(self) -> str:
        return f"{self.bank}:{self.source}:{self.ref}"
