"""Registre des fournisseurs de clubs disponibles."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from .base import ClubsProvider
from .football_data import FootballDataProvider, create_provider

_FACTORIES: dict[str, Callable[..., ClubsProvider]] = {
    FootballDataProvider.name: create_provider,
}


def _normalize_name(name: Any) -> str:
    if not isinstance(name, str):
        raise ValueError("Le nom du fournisseur doit être une chaîne de caractères.")
    return name.strip().lower()


def register_provider(name: str, factory: Callable[..., ClubsProvider]) -> None:
    """Enregistre (ou remplace) une fabrique de fournisseur sous un nom normalisé."""
    normalized = _normalize_name(name)
    if not normalized:
        raise ValueError("Le nom du fournisseur ne peut pas être vide.")
    if not callable(factory):
        raise TypeError("La fabrique doit être callable.")
    _FACTORIES[normalized] = factory


def get_clubs_provider(name: str | None = None, **kwargs: Any) -> ClubsProvider:
    """Instancie le fournisseur demandé (ou celui défini par CLUBS_PROVIDER)."""
    if name is None:
        raw = os.getenv("CLUBS_PROVIDER")
        if raw is None or not raw.strip():
            raw = FootballDataProvider.name
        name = raw

    normalized = _normalize_name(name)
    factory = _FACTORIES.get(normalized)
    if factory is None:
        valid = ", ".join(sorted(_FACTORIES))
        raise ValueError(
            f"Fournisseur inconnu: {normalized!r}. Fournisseurs valides: {valid}"
        )
    return factory(**kwargs)
