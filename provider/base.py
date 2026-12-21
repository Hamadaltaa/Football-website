"""Modèles neutres et contrat de fournisseur de clubs pour Pitchside.

Ce module ne connaît aucun fournisseur concret et n'effectue aucun appel réseau.
"""

from __future__ import annotations

from dataclasses import dataclass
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
