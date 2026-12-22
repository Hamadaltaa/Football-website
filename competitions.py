"""Catalogue unique des compétitions Pitchside.

Ce fichier est la source de vérité pour les codes, noms, pays et l'ordre
d'affichage des compétitions supportées par l'application. Il ne contient
aucun identifiant fournisseur (par exemple les IDs football-data.org) :
le mapping vers un fournisseur concret appartient à la couche provider.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Competition:
    """Définition normalisée d'une compétition Pitchside."""

    code: str
    name: str
    country: str
    order: int
    enabled: bool = True
    season_kind: str = "split"


COMPETITIONS: dict[str, Competition] = {
    "PL": Competition(code="PL", name="Premier League", country="England", order=1),
    "CL": Competition(code="CL", name="UEFA Champions League", country="World", order=2),
    "FL1": Competition(code="FL1", name="Ligue 1", country="France", order=3),
    "BL1": Competition(code="BL1", name="Bundesliga", country="Germany", order=4),
    "SA": Competition(code="SA", name="Serie A", country="Italy", order=5),
    "DED": Competition(code="DED", name="Eredivisie", country="Netherlands", order=6),
    "PD": Competition(code="PD", name="La Liga", country="Spain", order=7),
}


def get_competition(code: str) -> Competition | None:
    """Retourne la compétition correspondant au code (insensible à la casse).

    Retourne None si le code est vide, n'est pas une chaîne ou est inconnu.
    """
    if not isinstance(code, str):
        return None
    normalized = code.strip().upper()
    if not normalized:
        return None
    return COMPETITIONS.get(normalized)


def enabled_competitions() -> list[Competition]:
    """Compétitions activées, triées par ordre d'affichage croissant."""
    return sorted(
        (competition for competition in COMPETITIONS.values() if competition.enabled),
        key=lambda competition: competition.order,
    )


def season_for(code: str, today: date) -> int:
    """Retourne la saison de la compétition pour la date donnée.

    Lève ValueError si le code est inconnu.
    """
    competition = get_competition(code)
    if competition is None:
        valid_codes = ", ".join(COMPETITIONS.keys())
        raise ValueError(
            f"Code de compétition inconnu : {code!r}. Codes valides : {valid_codes}"
        )
    if competition.season_kind == "calendar":
        return today.year
    return today.year if today.month >= 7 else today.year - 1
