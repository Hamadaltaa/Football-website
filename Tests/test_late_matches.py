"""Tests unitaires de ``main._refresh_late_matches`` et ``main._load_scores``.

Aucun appel réseau : un fournisseur factice (``FakeProvider``) et le cache
mémoire sont les seuls collaborateurs. L'horloge ``time.time()`` partagée par
``main.py`` et ``cache.py`` est figée via ``monkeypatch`` (``FakeClock``).

Sections :
1. Fenêtre de revérification et ordre décroissant du kickoff.
2. Quota de 3 appels fournisseur, les plus récents d'abord.
3. Entrée cache appliquée même quand le quota est atteint.
4. Panne fournisseur (``ProviderError`` / ``asyncio.TimeoutError``) coupe les
   appels suivants.
5. ``get_match`` qui retourne ``None``.
6. TTL unitaire (86400 s fini / 600 s en attente).
7. TTL de la liste plafonné à 600 s quand il reste des matchs à vérifier
   (via ``_load_scores``).
8. Fournisseur sans ``get_match``.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Configuration obligatoire AVANT l'import de main.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("JWT_SECRET", "pitchside-test-secret-0123456789abcdefghijklmnopqrstuvwxyz")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import cache  # noqa: E402
import main  # noqa: E402
from provider.base import ProviderError, ProviderMatch  # noqa: E402


class FakeClock:
    """Horloge contrôlée partagée par main.py et cache.py via time.time."""

    def __init__(self, now: float = 1_700_000_000.0) -> None:
        self.now = float(now)

    def time(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _utc_date(now: float, age_hours: float) -> str:
    """Chaîne ISO UTC pour un coup d'envoi ``age_hours`` avant ``now``."""
    return (
        datetime.fromtimestamp(now - age_hours * 3600, tz=timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _make_match(
    clock: FakeClock,
    *,
    match_id: int,
    status: str = "SCHEDULED",
    age_hours: float = 5.0,
    competition_code: str = "PL",
) -> ProviderMatch:
    """Construit un ProviderMatch dont le coup d'envoi est daté relativement."""
    return ProviderMatch(
        provider_id=str(match_id),
        competition_code=competition_code,
        utc_date=_utc_date(clock.now, age_hours),
        status=status,
        home_name="Home",
        away_name="Away",
    )


class FakeProvider:
    """Fournisseur factice sans aucun appel réseau."""

    def __init__(self) -> None:
        self.get_match_calls: list[int] = []
        self.get_matches_calls: list[tuple[list[str], date, date]] = []
        self.returns: dict[int, ProviderMatch | None] = {}
        self.side_effect: BaseException | None = None

    async def get_match(self, match_id: int) -> ProviderMatch | None:
        self.get_match_calls.append(match_id)
        if self.side_effect is not None:
            raise self.side_effect
        return self.returns.get(match_id)

    async def get_matches(
        self, codes: list[str], start: date, end: date
    ) -> list[ProviderMatch]:
        self.get_matches_calls.append((codes, start, end))
        return [match for match in self.returns.values() if match is not None]


def _make_app(clock: FakeClock, provider: FakeProvider) -> SimpleNamespace:
    app = SimpleNamespace()
    app.state = SimpleNamespace()
    app.state.cache = cache.MemoryCacheStore()
    app.state.metrics = main.Metrics()
    app.state.shutting_down = False
    app.state.provider = provider
    return app


def _install_clock(monkeypatch: pytest.MonkeyPatch, clock: FakeClock) -> None:
    # Patch le module time partagé : fige time.time() pour main et cache.
    monkeypatch.setattr(time, "time", clock.time)


# ---------------------------------------------------------------------------
# 1. Fenêtre de revérification et ordre décroissant du kickoff
# ---------------------------------------------------------------------------


async def test_candidats_dans_fenetre_uniquement_et_ordre_decroissant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    provider = FakeProvider()
    app = _make_app(clock, provider)
    _install_clock(monkeypatch, clock)

    now = clock.now
    rows = [
        {"id": 100, "status": "FINISHED", "timestamp": now - 5 * 3600},  # termine
        {"id": 101, "status": "SCHEDULED", "timestamp": now - 60 * 60},  # trop recent
        {"id": 102, "status": "SCHEDULED", "timestamp": now - 100 * 3600},  # trop ancien
        {"status": "SCHEDULED", "timestamp": now - 5 * 3600},  # sans id
        {"id": 1, "status": "SCHEDULED", "timestamp": now - 5 * 3600},  # candidat (recent)
        {"id": 2, "status": "TIMED", "timestamp": now - 10 * 3600},  # candidat
        {"id": 3, "status": "LIVE", "timestamp": now - 20 * 3600},  # candidat (ancien)
    ]
    intouches = [dict(row) for row in rows[:4]]

    provider.returns[1] = _make_match(clock, match_id=1, status="FINISHED", age_hours=5.0)
    provider.returns[2] = _make_match(clock, match_id=2, status="FINISHED", age_hours=10.0)
    provider.returns[3] = _make_match(clock, match_id=3, status="FINISHED", age_hours=20.0)

    pending = await main._refresh_late_matches(app, provider, rows)

    assert pending is False
    # Appels par ordre de kickoff decroissant (le plus recent d'abord).
    assert provider.get_match_calls == [1, 2, 3]
    # Les non-candidats restent inchanges.
    assert rows[:4] == intouches
    # Les candidats sont remplaces par les matchs normalises (termines).
    for index in (4, 5, 6):
        assert rows[index]["status"] == "FINISHED"
        assert rows[index]["competition_code"] == "PL"


# ---------------------------------------------------------------------------
# 2. Quota de 3 appels fournisseur, les plus recents d'abord
# ---------------------------------------------------------------------------


async def test_quota_trois_appels_plus_recents_d_abord(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    provider = FakeProvider()
    app = _make_app(clock, provider)
    _install_clock(monkeypatch, clock)

    now = clock.now
    ages = {1: 5.0, 2: 10.0, 3: 15.0, 4: 20.0, 5: 25.0}
    rows = [
        {"id": match_id, "status": "SCHEDULED", "timestamp": now - age * 3600}
        for match_id, age in ages.items()
    ]
    for match_id in (1, 2, 3):
        provider.returns[match_id] = _make_match(
            clock, match_id=match_id, status="FINISHED", age_hours=ages[match_id]
        )

    pending = await main._refresh_late_matches(app, provider, rows)

    assert pending is True
    # Exactement les 3 plus recents (par timestamp decroissant) sont appeles.
    assert provider.get_match_calls == [1, 2, 3]
    for index in (0, 1, 2):
        assert rows[index]["status"] == "FINISHED"
    # Les 4e et 5e lignes ne sont pas appelees et restent inchanges.
    assert rows[3] == {"id": 4, "status": "SCHEDULED", "timestamp": now - 20 * 3600}
    assert rows[4] == {"id": 5, "status": "SCHEDULED", "timestamp": now - 25 * 3600}


# ---------------------------------------------------------------------------
# 3. Entree cache appliquee meme quand le quota est atteint
# ---------------------------------------------------------------------------


async def test_entree_cache_appliquee_malgre_quota_atteint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    provider = FakeProvider()
    app = _make_app(clock, provider)
    _install_clock(monkeypatch, clock)

    now = clock.now
    ages = {1: 5.0, 2: 10.0, 3: 15.0, 4: 20.0}
    rows = [
        {"id": match_id, "status": "SCHEDULED", "timestamp": now - age * 3600}
        for match_id, age in ages.items()
    ]
    for match_id in (1, 2, 3):
        provider.returns[match_id] = _make_match(
            clock, match_id=match_id, status="FINISHED", age_hours=ages[match_id]
        )

    # Entree cache fraiche pour le 4e candidat (id 4) : pas d'appel fournisseur.
    cached_row = {"id": 4, "status": "FINISHED", "competition_code": "PL", "cached": True}
    await app.state.cache.set(
        f"{main.LATE_MATCH_CACHE_KEY_PREFIX}4",
        {"row": cached_row},
        ttl=main.LATE_MATCH_CACHE_TTL_PENDING,
        stale_ttl=main.LATE_MATCH_CACHE_STALE_TTL,
    )

    pending = await main._refresh_late_matches(app, provider, rows)

    assert pending is False
    assert provider.get_match_calls == [1, 2, 3]  # pas de 4e appel fournisseur
    assert rows[3] == dict(cached_row)  # remplace par le cache
    entry = app.state.cache._entries.get(f"{main.LATE_MATCH_CACHE_KEY_PREFIX}4")
    assert entry is not None
    assert entry.value == {"row": cached_row}


# ---------------------------------------------------------------------------
# 4. Panne fournisseur coupe les appels suivants
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "exc",
    [
        pytest.param(ProviderError("panne fournisseur"), id="provider-error"),
        pytest.param(asyncio.TimeoutError(), id="timeout"),
    ],
)
async def test_panne_coupe_appels_suivants(
    monkeypatch: pytest.MonkeyPatch, exc: BaseException
) -> None:
    clock = FakeClock()
    provider = FakeProvider()
    app = _make_app(clock, provider)
    _install_clock(monkeypatch, clock)

    now = clock.now
    ages = {1: 5.0, 2: 10.0, 3: 15.0, 4: 20.0}
    rows = [
        {"id": match_id, "status": "SCHEDULED", "timestamp": now - age * 3600}
        for match_id, age in ages.items()
    ]
    provider.side_effect = exc
    # id 1 echoue ; id 2 possede une entree cache fraiche ; id 3 et 4 n'en ont pas.
    cached_row = {"id": 2, "status": "SCHEDULED", "competition_code": "PL", "cached": True}
    await app.state.cache.set(
        f"{main.LATE_MATCH_CACHE_KEY_PREFIX}2",
        {"row": cached_row},
        ttl=main.LATE_MATCH_CACHE_TTL_PENDING,
        stale_ttl=main.LATE_MATCH_CACHE_STALE_TTL,
    )

    pending = await main._refresh_late_matches(app, provider, rows)

    assert pending is True
    # Seul le premier candidat consomme (et epuise) le quota.
    assert provider.get_match_calls == [1]
    assert rows[0] == {"id": 1, "status": "SCHEDULED", "timestamp": now - 5 * 3600}  # inchange
    assert rows[1] == dict(cached_row)  # cache applique malgre le quota epuise
    assert rows[2] == {"id": 3, "status": "SCHEDULED", "timestamp": now - 15 * 3600}  # inchange
    assert rows[3] == {"id": 4, "status": "SCHEDULED", "timestamp": now - 20 * 3600}  # inchange


# ---------------------------------------------------------------------------
# 5. get_match qui retourne None
# ---------------------------------------------------------------------------


async def test_get_match_retourne_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    provider = FakeProvider()
    app = _make_app(clock, provider)
    _install_clock(monkeypatch, clock)

    now = clock.now
    row = {"id": 1, "status": "SCHEDULED", "timestamp": now - 5 * 3600}
    rows = [row]
    provider.returns[1] = None  # absent cote fournisseur

    pending = await main._refresh_late_matches(app, provider, rows)

    assert pending is True
    assert provider.get_match_calls == [1]  # un seul appel, pas de rappel immediat
    assert rows[0] == row  # ligne inchangee
    entry = app.state.cache._entries.get(f"{main.LATE_MATCH_CACHE_KEY_PREFIX}1")
    assert entry is not None
    assert entry.value == {"row": None}
    assert entry.expires_at - entry.stored_at == main.LATE_MATCH_CACHE_TTL_PENDING


# ---------------------------------------------------------------------------
# 6. TTL du cache unitaire selon le statut
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "expected_ttl"),
    [
        pytest.param("FINISHED", main.LATE_MATCH_CACHE_TTL_FINISHED, id="fini"),
        pytest.param("SCHEDULED", main.LATE_MATCH_CACHE_TTL_PENDING, id="en-attente"),
    ],
)
async def test_ttl_unitaire_selon_statut(
    monkeypatch: pytest.MonkeyPatch, status: str, expected_ttl: float
) -> None:
    clock = FakeClock()
    provider = FakeProvider()
    app = _make_app(clock, provider)
    _install_clock(monkeypatch, clock)

    now = clock.now
    rows = [{"id": 1, "status": "SCHEDULED", "timestamp": now - 5 * 3600}]
    provider.returns[1] = _make_match(clock, match_id=1, status=status, age_hours=5.0)

    pending = await main._refresh_late_matches(app, provider, rows)

    assert provider.get_match_calls == [1]
    entry = app.state.cache._entries.get(f"{main.LATE_MATCH_CACHE_KEY_PREFIX}1")
    assert entry is not None
    assert entry.expires_at - entry.stored_at == expected_ttl


# ---------------------------------------------------------------------------
# 7. TTL de la liste plafonne a 600 s quand il reste des matchs a verifier
# ---------------------------------------------------------------------------


async def test_ttl_liste_plafonne_a_600_quand_pending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    provider = FakeProvider()
    app = _make_app(clock, provider)
    _install_clock(monkeypatch, clock)

    start = date(2026, 12, 18)
    end = date(2026, 12, 19)
    # Match PL, coup d'envoi il y a 5 h (candidat), statut SCHEDULED => pending.
    provider.returns[42] = _make_match(clock, match_id=42, status="SCHEDULED", age_hours=5.0)

    rows, entry, is_stale = await main._load_scores(
        app, league_id=None, start=start, end=end, live=False, lang="fr"
    )

    assert len(rows) == 1
    assert rows[0]["competition_code"] == "PL"
    assert provider.get_match_calls == [42]  # un appel get_match a eu lieu
    assert is_stale is False
    # TTL adaptatif (> 600 car hors fenetre active => fallback 3600), plafonne a 600.
    assert entry.expires_at - entry.stored_at == 600


# ---------------------------------------------------------------------------
# 8. Fournisseur sans get_match
# ---------------------------------------------------------------------------


async def test_fournisseur_sans_get_match_retourne_faux(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    # Objet fournisseur sans attribut get_match (ni appelable).
    provider = SimpleNamespace(get_matches=lambda *args, **kwargs: [])
    app = _make_app(clock, provider)
    _install_clock(monkeypatch, clock)

    now = clock.now
    rows = [{"id": 1, "status": "SCHEDULED", "timestamp": now - 5 * 3600}]
    before = [dict(row) for row in rows]

    result = await main._refresh_late_matches(app, provider, rows)

    assert result is False
    assert rows == before
    assert app.state.cache._entries == {}
