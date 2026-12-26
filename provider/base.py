"""Modèles neutres et contrat de fournisseur de clubs pour Pitchside.

Ce module ne connaît aucun fournisseur concret et n'effectue aucun appel réseau.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class ProviderPlayer:
    """Joueur normalisé, indépendant du fournisseur."""

    provider_id: str
    name: str
    position: str | None = None
    date_of_birth: date | None = None
    nationality: str | None = None


@dataclass(frozen=True)
class ProviderClub:
    """Club normalisé, indépendant du fournisseur."""

    provider_id: str
    name: str
    short_name: str | None = None
    country: str | None = None
    founded: int | None = None
    address: str | None = None
    stadium: str | None = None
    website: str | None = None
    coach: str | None = None
    coach_nationality: str | None = None
    tla: str | None = None
    colors: str | None = None
    logo: str | None = None
    players: tuple[ProviderPlayer, ...] = ()

    @property
    def is_complete(self) -> bool:
        """Vrai si le club a un entraîneur renseigné et au moins un joueur."""
        return bool(self.coach and self.coach.strip()) and bool(self.players)


class ProviderError(Exception):
    """Erreur de base imputable à un fournisseur."""

    def __init__(self, message: str = "", retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ProviderAccessDenied(ProviderError):
    """Accès refusé par le fournisseur (HTTP 403)."""


class ProviderRateLimited(ProviderError):
    """Limite de débit du fournisseur atteinte (HTTP 429)."""

    def __init__(self, message: str = "", retry_after: float | None = None) -> None:
        super().__init__(message, retry_after=retry_after)


class ProviderUnavailable(ProviderError):
    """Fournisseur indisponible (5xx, timeout ou erreur réseau)."""


class ProviderBadResponse(ProviderError):
    """Réponse du fournisseur illisible ou de structure invalide."""


@runtime_checkable
class ClubsProvider(Protocol):
    """Contrat minimal d'un fournisseur de clubs par compétition."""

    name: str

    def supported_competitions(self) -> list[str]:
        """Codes de compétitions Pitchside supportés par ce fournisseur."""
        ...

    async def get_competition_clubs(self, competition_code: str) -> list[ProviderClub]:
        """Retourne les clubs normalisés d'une compétition Pitchside."""
        ...


# Les noms de champs ci-dessous sont normalisés et diffèrent volontairement
# du JSON football-data.org (home_team -> home_name, team -> team_name,
# goal_diff -> goal_difference). Le mapping vers /api/scores et /api/standings
# sera effectué dans un ticket ultérieur.


@dataclass(frozen=True)
class ProviderMatch:
    """Match normalisé, indépendant du fournisseur.

    Les champs optionnels diffèrent volontairement du JSON football-data.org
    et le mapping vers l'API publique sera fait ultérieurement.
    """

    provider_id: str
    competition_code: str
    # utc_date est une chaîne ISO 8601 UTC, telle que renvoyée par le fournisseur.
    utc_date: str
    status: str
    matchday: int | None = None
    home_name: str | None = None
    home_tla: str | None = None
    home_logo: str | None = None
    away_name: str | None = None
    away_tla: str | None = None
    away_logo: str | None = None
    home_score: int | None = None
    away_score: int | None = None
    home_penalties: int | None = None
    away_penalties: int | None = None
    minute: int | None = None
    competition_logo: str | None = None
    home_team_id: int | None = None
    away_team_id: int | None = None
    venue: str | None = None


@dataclass(frozen=True)
class ProviderStandingRow:
    """Ligne de classement normalisée, indépendante du fournisseur."""

    position: int
    team_name: str
    team_tla: str | None = None
    team_logo: str | None = None
    played: int | None = None
    won: int | None = None
    draw: int | None = None
    lost: int | None = None
    goals_for: int | None = None
    goals_against: int | None = None
    goal_difference: int | None = None
    points: int | None = None
    team_id: int | None = None
    form: str | None = None
    description: str | None = None


@dataclass(frozen=True)
class ProviderStandings:
    """Classement normalisé d'une compétition pour une saison."""

    competition_code: str
    season: int
    competition_logo: str | None = None
    rows: list[ProviderStandingRow] = field(default_factory=list)


@runtime_checkable
class MatchesProvider(Protocol):
    """Contrat minimal d'un fournisseur de matchs par compétition."""

    name: str

    def supported_competitions(self) -> list[str]:
        """Codes de compétitions Pitchside supportés par ce fournisseur."""
        ...

    async def get_matches(
        self, competition_codes: list[str], date_from: date, date_to: date
    ) -> list[ProviderMatch]:
        """Retourne les matchs normalisés sur une fenêtre de dates."""
        ...


@runtime_checkable
class StandingsProvider(Protocol):
    """Contrat minimal d'un fournisseur de classements par compétition."""

    name: str

    def supported_competitions(self) -> list[str]:
        """Codes de compétitions Pitchside supportés par ce fournisseur."""
        ...

    async def get_standings(
        self, code: str, season: int | None = None
    ) -> ProviderStandings:
        """Retourne le classement normalisé d'une compétition."""
        ...
