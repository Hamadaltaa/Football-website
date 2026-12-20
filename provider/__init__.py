"""Fournisseurs de données de clubs Pitchside (modèles neutres et registre)."""

from __future__ import annotations

from .base import (
    ClubsProvider,
    ProviderAccessDenied,
    ProviderBadResponse,
    ProviderClub,
    ProviderError,
    ProviderPlayer,
    ProviderRateLimited,
    ProviderUnavailable,
)
from .registry import get_clubs_provider, register_provider

__all__ = [
    "ClubsProvider",
    "ProviderAccessDenied",
    "ProviderBadResponse",
    "ProviderClub",
    "ProviderError",
    "ProviderPlayer",
    "ProviderRateLimited",
    "ProviderUnavailable",
    "get_clubs_provider",
    "register_provider",
]
