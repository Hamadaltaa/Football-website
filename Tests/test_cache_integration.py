"""Tests d'intégration du cache asynchrone (CacheStore) et des règles TTL.

Aucun appel réseau réel : le fournisseur football-data.org est remplacé soit
par un faux fournisseur injecté, soit par un provider réel branché sur un faux
transport. Aucun ``sleep`` réel : l'horloge est contrôlée via ``time.time``
(module stdlib partagé par main.py et cache.py) et les attentes utilisent des
``asyncio.Event``.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_JWT_SECRET = "pitchside-test-secret-0123456789abcdefghijklmnopqrstuvwxyz"
PROD_ORIGIN = "https://hamadaltaa.github.io"

# Configuration obligatoire AVANT l'import de main.
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET"] = TEST_JWT_SECRET
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["CORS_ORIGINS"] = (
    f"{PROD_ORIGIN},http://localhost:5500,http://127.0.0.1:5500"
)

import httpx  # noqa: E402

import auth  # noqa: E402
import competitions as competitions_catalog  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402
from provider.base import (  # noqa: E402
    ProviderStandingRow,
    ProviderStandings,
    ProviderUnavailable,
)

ALL_COMPETITION_CODES = ["PL", "CL", "FL1", "BL1", "SA", "DED", "PD"]


# ---------------------------------------------------------------------------
# Utilitaires : horloge contrôlée, environnement isolé, faux fournisseur
# ---------------------------------------------------------------------------


class FakeClock:
    """Horloge contrôlée ; ``FakeClock.time`` remplace ``time.time``."""

    def __init__(self, now: float) -> None:
        self.now = float(now)

    def time(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def _install_clock(monkeypatch: pytest.MonkeyPatch, now: datetime) -> FakeClock:
    clock = FakeClock(now.timestamp())
    monkeypatch.setattr(time, "time", clock.time)
    return clock


def _match_dict(
    utc_date: str,
    status: str = "SCHEDULED",
    competition_code: str = "PL",
) -> dict:
    return {
        "utcDate": utc_date,
        "status": status,
        "competition_code": competition_code,
    }


def _standings_cache_value(team_name: str = "Stale FC") -> dict:
    return {
        "season": 2026,
        "competition_logo": "https://example.test/stale-logo.png",
        "standings": [
            {
                "position": 1,
                "team": team_name,
                "team_logo": None,
                "team_id": 1,
                "played": 1,
                "won": 1,
                "draw": 0,
                "lost": 0,
                "goals_for": 1,
                "goals_against": 0,
                "goal_diff": 1,
                "points": 3,
                "form": "W",
                "description": None,
            }
        ],
    }


class FakeProvider:
    """Faux fournisseur comptant ses appels et contrôlable par événements."""

    def __init__(self, *, team_name: str = "Fresh FC") -> None:
        self.team_name = team_name
        self.match_calls: list[tuple[list[str], object, object]] = []
        self.standings_calls: list[tuple[str, int | None]] = []
        self.fail_matches = False
        self.fail_all_standings = False
        self.fail_standings_for: set[str] = set()
        self.matches_started: asyncio.Event | None = None
        self.matches_gate: asyncio.Event | None = None
        self.standings_started: asyncio.Event | None = None
        self.standings_gate: asyncio.Event | None = None
        self.closed = False

    async def get_matches(self, competition_codes, date_from, date_to):
        self.match_calls.append((list(competition_codes), date_from, date_to))
        if self.matches_started is not None:
            self.matches_started.set()
        if self.matches_gate is not None:
            await self.matches_gate.wait()
        if self.fail_matches:
            raise ProviderUnavailable("Fournisseur indisponible (HTTP 500).")
        return []

    async def get_standings(self, code, season=None):
        self.standings_calls.append((code, season))
        if self.standings_started is not None:
            self.standings_started.set()
        if self.standings_gate is not None:
            await self.standings_gate.wait()
        if self.fail_all_standings or code in self.fail_standings_for:
            raise ProviderUnavailable("Fournisseur indisponible (HTTP 500).")
        return ProviderStandings(
            competition_code=code,
            season=season if season is not None else 2026,
            competition_logo="https://example.test/pl-emblem.png",
            rows=[
                ProviderStandingRow(
                    position=1,
                    team_name=self.team_name,
                    team_id=1,
                    played=1,
                    won=1,
                    draw=0,
                    lost=0,
                    goals_for=1,
                    goals_against=0,
                    goal_difference=1,
                    points=3,
                    form="W",
                )
            ],
        )

    async def aclose(self) -> None:
        self.closed = True


def _install_provider_class(monkeypatch: pytest.MonkeyPatch, provider: FakeProvider):
    created = []

    def factory(*args, **kwargs):
        created.append((args, kwargs))
        return provider

    monkeypatch.setattr(main, "FootballDataProvider", factory)
    return created


@pytest.fixture()
def app_resources(tmp_path, monkeypatch):
    """Isole la base SQLite et l'environnement pour chaque test."""
    database_path = tmp_path / "pitchside_cache_integration_test.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path.as_posix()}")
    monkeypatch.delenv("PREWARM", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setattr(main, "APP_ENV", "test")

    db.dispose_engine()
    with auth._rate_limit_lock:
        auth._login_failures.clear()

    try:
        yield
    finally:
        db.dispose_engine()
        with auth._rate_limit_lock:
            auth._login_failures.clear()


@asynccontextmanager
async def _client_for(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        yield client


# ---------------------------------------------------------------------------
# 1. compute_scores_ttl (fonction pure)
# ---------------------------------------------------------------------------


def test_compute_scores_ttl_window_start_and_end_boundaries():
    match = _match_dict("2026-12-18T18:00:00Z", "SCHEDULED")

    # 10 minutes avant le premier coup d'envoi = début exact de fenêtre.
    assert main.compute_scores_ttl([match], _utc(2026, 12, 18, 17, 50)) == 60
    # 9 minutes avant le premier coup d'envoi.
    assert main.compute_scores_ttl([match], _utc(2026, 12, 18, 17, 51)) == 60

    # 150 minutes après le dernier coup d'envoi = fin exacte de fenêtre.
    assert main.compute_scores_ttl([match], _utc(2026, 12, 18, 20, 30)) == 60

    finished = _match_dict("2026-12-18T18:00:00Z", "FINISHED")
    assert main.compute_scores_ttl([finished], _utc(2026, 12, 18, 20, 30)) == 1800


def test_compute_scores_ttl_outside_window_until_next_opening_clamped():
    # Valeur intermédiaire exacte : 30 min avant l'ouverture (23:20 -> 23:50).
    match_next_day = _match_dict("2026-12-19T00:00:00Z", "SCHEDULED")
    assert (
        main.compute_scores_ttl([match_next_day], _utc(2026, 12, 18, 23, 20))
        == 1800
    )

    # Plancher 60 : prochaine ouverture dans 30 s.
    match = _match_dict("2026-12-18T18:00:00Z", "SCHEDULED")
    assert main.compute_scores_ttl([match], _utc(2026, 12, 18, 17, 49, 30)) == 60

    # Plafond 3600 : prochaine ouverture dans plus de 3600 s.
    match_far = _match_dict("2026-12-20T18:00:00Z", "SCHEDULED")
    assert main.compute_scores_ttl([match_far], _utc(2026, 12, 18, 10, 0)) == 3600

    # Sans match : 3600.
    assert main.compute_scores_ttl([], _utc(2026, 12, 18, 10, 0)) == 3600


# ---------------------------------------------------------------------------
# 2. compute_standings_ttl (fonction pure)
# ---------------------------------------------------------------------------


def test_compute_standings_ttl_match_in_window_returns_active_ttl():
    matches = [_match_dict("2026-12-18T18:00:00Z", "IN_PLAY", "PL")]
    assert (
        main.compute_standings_ttl("PL", matches, _utc(2026, 12, 18, 18, 5)) == 300
    )


def test_compute_standings_ttl_no_active_match_in_window_returns_idle_ttl():
    other_competition = [_match_dict("2026-12-18T18:00:00Z", "IN_PLAY", "SA")]
    assert (
        main.compute_standings_ttl(
            "PL", other_competition, _utc(2026, 12, 18, 18, 5)
        )
        == 21600
    )

    outside_window = [_match_dict("2026-12-18T18:00:00Z", "FINISHED", "PL")]
    assert (
        main.compute_standings_ttl("PL", outside_window, _utc(2026, 12, 18, 23, 0))
        == 21600
    )


def test_compute_standings_ttl_no_data_returns_no_data_ttl():
    now = _utc(2026, 12, 18, 18, 5)
    assert main.compute_standings_ttl("PL", None, now) == 1800
    assert main.compute_standings_ttl("PL", [], now) == 1800


# ---------------------------------------------------------------------------
# 3. Entrée périmée + rechargement concurrent (verrou par clé)
# ---------------------------------------------------------------------------


async def test_stale_entry_concurrent_requests_single_revalidation_then_fresh(
    app_resources, monkeypatch
):
    clock = _install_clock(monkeypatch, _utc(2026, 12, 18, 17, 0))
    stale_value = _standings_cache_value("Stale FC")

    async with main.lifespan(main.app):
        app = main.app
        provider = FakeProvider(team_name="Fresh FC")
        provider.standings_gate = asyncio.Event()
        provider.standings_started = asyncio.Event()
        app.state.provider = provider

        cache_store = app.state.cache
        key = "standings:PL:2026"
        await cache_store.set(key, stale_value, 1, 3600)
        clock.advance(2)

        async with _client_for(app) as client:
            responses = await asyncio.wait_for(
                asyncio.gather(
                    *(
                        client.get("/api/standings/PL", params={"season": 2026})
                        for _ in range(3)
                    )
                ),
                timeout=2,
            )

            # Les 3 réponses reviennent immédiatement avec les données périmées,
            # pendant que le provider est toujours bloqué sur son événement.
            for response in responses:
                assert response.status_code == 200, response.text
                assert response.headers["X-Pitchside-Cache"] == "stale"
                body = response.json()
                assert body["stale"] is True
                assert body["standings"][0]["team"] == "Stale FC"

            await asyncio.wait_for(provider.standings_started.wait(), timeout=1)
            # Un seul appel provider (verrou par clé / tâche unique).
            assert len(provider.standings_calls) == 1
            pending = [
                task for task in app.state.revalidate_tasks if not task.done()
            ]
            assert len(pending) == 1

            provider.standings_gate.set()
            await asyncio.wait_for(
                asyncio.gather(*pending, return_exceptions=True), timeout=1
            )

            fresh = await client.get(
                "/api/standings/PL", params={"season": 2026}
            )
            assert fresh.status_code == 200, fresh.text
            assert fresh.headers["X-Pitchside-Cache"] == "fresh-or-hit"
            fresh_body = fresh.json()
            assert fresh_body["stale"] is False
            assert fresh_body["standings"][0]["team"] == "Fresh FC"
            assert len(provider.standings_calls) == 1


# ---------------------------------------------------------------------------
# 4. Délai après échec fournisseur (backoff exponentiel borné + reset)
# ---------------------------------------------------------------------------


async def test_provider_failure_backoff_schedule_cap_and_reset_on_success(
    app_resources, monkeypatch
):
    clock = _install_clock(monkeypatch, _utc(2026, 12, 18, 12, 0))
    expected_error = {"detail": "Erreur du fournisseur football."}

    async with main.lifespan(main.app):
        app = main.app
        provider = FakeProvider()
        provider.fail_all_standings = True
        app.state.provider = provider

        async with _client_for(app) as client:
            first = await client.get(
                "/api/standings/PL", params={"season": 2026}
            )
            assert first.status_code == 502
            assert first.json() == expected_error
            assert len(provider.standings_calls) == 1

            failure_time = clock.now
            expected_calls = 1
            # Délais après échecs consécutifs : 30, 60, 120, 240, 300, 300.
            for delay in (30, 60, 120, 240, 300, 300):
                clock.now = failure_time + delay - 0.001
                blocked = await client.get(
                    "/api/standings/PL", params={"season": 2026}
                )
                assert blocked.status_code == 502
                assert blocked.json() == expected_error
                assert len(provider.standings_calls) == expected_calls

                clock.now = failure_time + delay
                retried = await client.get(
                    "/api/standings/PL", params={"season": 2026}
                )
                expected_calls += 1
                assert len(provider.standings_calls) == expected_calls
                assert retried.status_code == 502
                assert retried.json() == expected_error
                failure_time = clock.now

            # Succès après expiration du dernier backoff (300 s).
            clock.now = failure_time + 300
            provider.fail_all_standings = False
            success = await client.get(
                "/api/standings/PL", params={"season": 2026}
            )
            assert success.status_code == 200, success.text
            assert success.json()["stale"] is False
            expected_calls += 1
            assert len(provider.standings_calls) == expected_calls
            success_time = clock.now

            # Avancer au-delà de stale_until (TTL 1800 + stale 86400).
            clock.now = success_time + 1800 + 86400 + 10
            assert await app.state.cache.get("standings:PL:2026") is None

            # Nouvel échec : la séquence doit repartir de 30 s.
            provider.fail_all_standings = True
            new_failure = await client.get(
                "/api/standings/PL", params={"season": 2026}
            )
            expected_calls += 1
            assert len(provider.standings_calls) == expected_calls
            assert new_failure.status_code == 502
            assert new_failure.json() == expected_error
            failure_time = clock.now

            clock.now = failure_time + 29
            still_blocked = await client.get(
                "/api/standings/PL", params={"season": 2026}
            )
            assert still_blocked.status_code == 502
            assert still_blocked.json() == expected_error
            assert len(provider.standings_calls) == expected_calls

            clock.now = failure_time + 30
            retried_after_reset = await client.get(
                "/api/standings/PL", params={"season": 2026}
            )
            expected_calls += 1
            assert len(provider.standings_calls) == expected_calls
            assert retried_after_reset.status_code == 502
            assert retried_after_reset.json() == expected_error


# ---------------------------------------------------------------------------
# 5. Préchauffage (prewarm)
# ---------------------------------------------------------------------------


async def test_prewarm_disabled_in_test_env(app_resources, monkeypatch):
    provider = FakeProvider()
    created = _install_provider_class(monkeypatch, provider)

    async with main.lifespan(main.app):
        app = main.app
        assert app.state.prewarm_task is None
        await asyncio.sleep(0)
        assert len(created) == 1
        assert provider.match_calls == []
        assert provider.standings_calls == []
    assert provider.closed is True


async def test_prewarm_disabled_with_prewarm_zero(app_resources, monkeypatch):
    monkeypatch.setattr(main, "APP_ENV", "development")
    monkeypatch.setenv("PREWARM", "0")
    provider = FakeProvider()
    _install_provider_class(monkeypatch, provider)

    async with main.lifespan(main.app):
        app = main.app
        assert app.state.prewarm_task is None
        await asyncio.sleep(0)
        assert provider.match_calls == []
        assert provider.standings_calls == []


async def test_prewarm_enabled_calls_scores_then_standings_in_catalog_order(
    app_resources, monkeypatch
):
    monkeypatch.setattr(main, "APP_ENV", "development")
    monkeypatch.delenv("PREWARM", raising=False)
    today = datetime.now(main.CASABLANCA_TZ).date()
    provider = FakeProvider()
    _install_provider_class(monkeypatch, provider)

    async with main.lifespan(main.app):
        app = main.app
        task = app.state.prewarm_task
        assert task is not None
        await asyncio.wait_for(task, timeout=2)

        assert len(provider.match_calls) == 1
        codes, date_from, date_to = provider.match_calls[0]
        assert codes == ALL_COMPETITION_CODES
        assert date_from == today
        assert date_to == today

        assert [code for code, _season in provider.standings_calls] == (
            ALL_COMPETITION_CODES
        )
        for code, season in provider.standings_calls:
            assert season == competitions_catalog.season_for(code, today)


async def test_prewarm_step_failure_does_not_stop_remaining_steps(
    app_resources, monkeypatch
):
    monkeypatch.setattr(main, "APP_ENV", "development")
    monkeypatch.delenv("PREWARM", raising=False)
    provider = FakeProvider()
    provider.fail_matches = True
    provider.fail_standings_for = {"BL1"}
    _install_provider_class(monkeypatch, provider)

    async with main.lifespan(main.app):
        app = main.app
        task = app.state.prewarm_task
        assert task is not None
        await asyncio.wait_for(task, timeout=2)

        assert len(provider.match_calls) == 1
        assert [code for code, _season in provider.standings_calls] == (
            ALL_COMPETITION_CODES
        )
        # 1 tentative scores + 7 tentatives classements malgré 2 échecs.
        assert len(provider.match_calls) + len(provider.standings_calls) == 8


async def test_health_responds_while_prewarm_provider_is_blocked(
    app_resources, monkeypatch
):
    monkeypatch.setattr(main, "APP_ENV", "development")
    monkeypatch.delenv("PREWARM", raising=False)
    provider = FakeProvider()
    provider.matches_gate = asyncio.Event()
    provider.matches_started = asyncio.Event()
    _install_provider_class(monkeypatch, provider)

    async with main.lifespan(main.app):
        app = main.app
        await asyncio.wait_for(provider.matches_started.wait(), timeout=1)

        async with _client_for(app) as client:
            health = await asyncio.wait_for(client.get("/health"), timeout=1)
            assert health.status_code == 200, health.text
            assert health.json()["status"] == "ok"
            assert provider.standings_calls == []

        provider.matches_gate.set()
        await asyncio.wait_for(app.state.prewarm_task, timeout=2)


async def test_lifespan_shutdown_leaves_no_pending_background_tasks(
    app_resources, monkeypatch
):
    monkeypatch.setattr(main, "APP_ENV", "development")
    monkeypatch.delenv("PREWARM", raising=False)
    clock = _install_clock(monkeypatch, _utc(2026, 12, 18, 17, 0))
    stale_value = _standings_cache_value("Stale FC")

    provider = FakeProvider()
    provider.matches_gate = asyncio.Event()
    provider.matches_started = asyncio.Event()
    provider.standings_gate = asyncio.Event()
    provider.standings_started = asyncio.Event()
    _install_provider_class(monkeypatch, provider)

    prewarm_task = None
    purge_task = None
    revalidate_tasks = []

    async with main.lifespan(main.app):
        app = main.app
        await asyncio.wait_for(provider.matches_started.wait(), timeout=1)
        prewarm_task = app.state.prewarm_task
        purge_task = app.state.purge_task
        assert prewarm_task is not None and not prewarm_task.done()
        assert purge_task is not None and not purge_task.done()

        cache_store = app.state.cache
        await cache_store.set("standings:PL:2026", stale_value, 1, 3600)
        clock.advance(2)

        async with _client_for(app) as client:
            response = await asyncio.wait_for(
                client.get("/api/standings/PL", params={"season": 2026}),
                timeout=1,
            )
            assert response.status_code == 200, response.text
            assert response.headers["X-Pitchside-Cache"] == "stale"

        await asyncio.wait_for(provider.standings_started.wait(), timeout=1)
        revalidate_tasks = [
            task for task in app.state.revalidate_tasks if not task.done()
        ]
        assert len(revalidate_tasks) == 1

    assert prewarm_task.done()
    assert purge_task.done()
    assert all(task.done() for task in revalidate_tasks)
    assert prewarm_task.cancelled()
    assert purge_task.cancelled()
    assert all(task.cancelled() for task in revalidate_tasks)
    assert app.state.deferred_cleanup_task is None
    assert app.state.unclosed_resources is None
    assert app.state.revalidate_tasks == set()


# ---------------------------------------------------------------------------
# 6. En-têtes /api/standings + exposition CORS
# ---------------------------------------------------------------------------


async def test_standings_exposes_cache_headers_and_cors_to_localhost(
    app_resources, monkeypatch
):
    clock = _install_clock(monkeypatch, _utc(2026, 12, 18, 17, 0))
    origin = "http://localhost:5500"

    async with main.lifespan(main.app):
        app = main.app
        provider = FakeProvider()
        app.state.provider = provider

        async with _client_for(app) as client:
            response = await client.get(
                "/api/standings/PL",
                params={"season": 2026},
                headers={"Origin": origin},
            )

        assert response.status_code == 200, response.text
        assert response.headers.get("access-control-allow-origin") == origin
        assert response.headers["X-Pitchside-Cache"] == "fresh-or-hit"

        updated_at = response.headers["X-Pitchside-Updated-At"]
        assert isinstance(updated_at, str) and updated_at
        parsed_updated_at = datetime.fromisoformat(
            updated_at.replace("Z", "+00:00")
        )
        assert parsed_updated_at.tzinfo is not None
        assert parsed_updated_at.utcoffset().total_seconds() == 0

        poll_after = response.headers["X-Pitchside-Poll-After"]
        assert poll_after.isdigit()
        assert int(poll_after) > 0
        # Aucun match connu => TTL classement 1800 s, entrée fraîche.
        assert poll_after == "1800"

        exposed_raw = response.headers.get("access-control-expose-headers", "")
        exposed = {
            item.strip().lower()
            for item in exposed_raw.split(",")
            if item.strip()
        }
        assert {
            "x-pitchside-cache",
            "x-pitchside-updated-at",
            "x-pitchside-poll-after",
        } <= exposed

        body = response.json()
        assert body["stale"] is False
        assert body["updated_at"] == updated_at
        assert clock.now == _utc(2026, 12, 18, 17, 0).timestamp()


# ---------------------------------------------------------------------------
# 7. Instantané de matchs (app.state.matches_snapshot via /api/scores)
# ---------------------------------------------------------------------------


def _freeze_main_calendar(
    monkeypatch: pytest.MonkeyPatch, frozen_now_utc: datetime
) -> None:
    """Fige ``main.datetime.now()`` sans casser ``isinstance(..., datetime)``.

    Remplace uniquement le symbole ``datetime`` du module ``main`` par une
    sous-classe de ``datetime`` dont ``now()`` retourne l'instant fixé. Les
    valeurs produites restent des instances de ``datetime``.
    """

    class FrozenDateTime(datetime):
        @classmethod
        def _wrap(cls, value: datetime) -> "FrozenDateTime":
            return cls(
                value.year,
                value.month,
                value.day,
                value.hour,
                value.minute,
                value.second,
                value.microsecond,
                tzinfo=value.tzinfo,
                fold=value.fold,
            )

        @classmethod
        def now(cls, tz=None):
            if tz is None:
                base = frozen_now_utc.replace(tzinfo=None)
            else:
                base = frozen_now_utc.astimezone(tz)
            return cls._wrap(base)

        @classmethod
        def fromtimestamp(cls, timestamp, tz=None):
            return cls._wrap(datetime.fromtimestamp(timestamp, tz))

        @classmethod
        def fromisoformat(cls, date_string):
            return cls._wrap(datetime.fromisoformat(date_string))

        @classmethod
        def utcnow(cls):
            return cls._wrap(frozen_now_utc.replace(tzinfo=None))

    monkeypatch.setattr(main, "datetime", FrozenDateTime)


def _freeze_clock_and_calendar(
    monkeypatch: pytest.MonkeyPatch, frozen_now_utc: datetime
) -> FakeClock:
    clock = _install_clock(monkeypatch, frozen_now_utc)
    _freeze_main_calendar(monkeypatch, frozen_now_utc)
    return clock


def _provider_match(
    competition_code: str,
    utc_date: str,
    *,
    provider_id: str = "101",
    status: str = "SCHEDULED",
    home_name: str = "Home FC",
    away_name: str = "Away FC",
):
    from provider.base import ProviderMatch

    return ProviderMatch(
        provider_id=provider_id,
        competition_code=competition_code,
        utc_date=utc_date,
        status=status,
        home_name=home_name,
        away_name=away_name,
    )


class SnapshotProvider(FakeProvider):
    """FakeProvider local retournant des ProviderMatch configurables."""

    def __init__(self, matches=None, *, team_name: str = "Fresh FC") -> None:
        super().__init__(team_name=team_name)
        self.matches = list(matches or [])

    async def get_matches(self, competition_codes, date_from, date_to):
        self.match_calls.append((list(competition_codes), date_from, date_to))
        if self.matches_started is not None:
            self.matches_started.set()
        if self.matches_gate is not None:
            await self.matches_gate.wait()
        if self.fail_matches:
            raise ProviderUnavailable("Fournisseur indisponible (HTTP 500).")
        return list(self.matches)


def _snapshot_copy(snapshot: dict) -> dict:
    return {
        code: [dict(row) for row in rows]
        for code, rows in snapshot.items()
    }


async def test_scores_snapshot_fills_competition_codes_for_today(
    app_resources, monkeypatch
):
    frozen_now = _utc(2026, 12, 18, 12, 0)
    _freeze_clock_and_calendar(monkeypatch, frozen_now)
    provider = SnapshotProvider(
        [
            _provider_match(
                "PL",
                "2026-12-18T18:00:00Z",
                provider_id="101",
                home_name="Arsenal",
                away_name="Chelsea",
            ),
            _provider_match(
                "PD",
                "2026-12-18T20:00:00Z",
                provider_id="102",
                home_name="Real Madrid",
                away_name="Sevilla",
            ),
        ]
    )

    async with main.lifespan(main.app):
        app = main.app
        app.state.provider = provider
        async with _client_for(app) as client:
            response = await client.get(
                "/api/scores",
                params={"from": "2026-12-18", "to": "2026-12-18"},
            )

        assert response.status_code == 200, response.text
        rows = response.json()
        assert [row["competition_code"] for row in rows] == ["PL", "PD"]

        snapshot = app.state.matches_snapshot
        assert set(snapshot) == {"PL", "PD"}
        assert snapshot["PL"] == [
            row for row in rows if row["competition_code"] == "PL"
        ]
        assert snapshot["PD"] == [
            row for row in rows if row["competition_code"] == "PD"
        ]
        assert snapshot["PL"][0]["home_team"] == "Arsenal"
        assert snapshot["PL"][0]["status_label"] == "À venir"
        assert snapshot["PD"][0]["country"] == "Spain"


async def test_scores_snapshot_untouched_when_range_excludes_today(
    app_resources, monkeypatch
):
    frozen_now = _utc(2026, 12, 18, 12, 0)
    _freeze_clock_and_calendar(monkeypatch, frozen_now)
    provider = SnapshotProvider(
        [
            _provider_match(
                "PL",
                "2026-12-18T18:00:00Z",
                provider_id="201",
                home_name="Today FC",
            )
        ]
    )

    async with main.lifespan(main.app):
        app = main.app
        app.state.provider = provider
        async with _client_for(app) as client:
            first = await client.get(
                "/api/scores",
                params={"from": "2026-12-18", "to": "2026-12-18"},
            )
            assert first.status_code == 200, first.text
            snapshot_before = _snapshot_copy(app.state.matches_snapshot)
            assert set(snapshot_before) == {"PL"}

            provider.matches = [
                _provider_match(
                    "PD",
                    "2026-12-20T18:00:00Z",
                    provider_id="202",
                    home_name="Other Day FC",
                )
            ]
            other_day = await client.get(
                "/api/scores",
                params={"from": "2026-12-20", "to": "2026-12-20"},
            )
            assert other_day.status_code == 200, other_day.text
            assert [row["competition_code"] for row in other_day.json()] == [
                "PD"
            ]
            assert app.state.matches_snapshot == snapshot_before


async def test_scores_snapshot_replaces_single_competition_without_touching_others(
    app_resources, monkeypatch
):
    frozen_now = _utc(2026, 12, 18, 12, 0)
    _freeze_clock_and_calendar(monkeypatch, frozen_now)
    provider = SnapshotProvider(
        [
            _provider_match(
                "PL",
                "2026-12-18T18:00:00Z",
                provider_id="301",
                home_name="Old PL 1",
            ),
            _provider_match(
                "PL",
                "2026-12-18T20:00:00Z",
                provider_id="302",
                home_name="Old PL 2",
            ),
            _provider_match(
                "PD",
                "2026-12-18T19:00:00Z",
                provider_id="303",
                home_name="PD One",
            ),
        ]
    )

    async with main.lifespan(main.app):
        app = main.app
        app.state.provider = provider
        async with _client_for(app) as client:
            first = await client.get(
                "/api/scores",
                params={"from": "2026-12-18", "to": "2026-12-18"},
            )
            assert first.status_code == 200, first.text
            assert len(app.state.matches_snapshot["PL"]) == 2
            pd_before = [
                dict(row) for row in app.state.matches_snapshot["PD"]
            ]

            provider.matches = [
                _provider_match(
                    "PL",
                    "2026-12-18T21:00:00Z",
                    provider_id="304",
                    home_name="New PL",
                )
            ]
            second = await client.get(
                "/api/scores",
                params={"from": "2026-12-18", "to": "2026-12-19"},
            )
            assert second.status_code == 200, second.text
            second_rows = second.json()
            assert [row["competition_code"] for row in second_rows] == [
                "PL"
            ]

            snapshot = app.state.matches_snapshot
            # PL est entièrement remplacée (aucune fusion avec les 2
            # anciens matchs), PD reste intact.
            assert [row["id"] for row in snapshot["PL"]] == [304]
            assert snapshot["PL"] == second_rows
            assert snapshot["PL"][0]["home_team"] == "New PL"
            assert snapshot["PD"] == pd_before


async def test_prewarm_does_not_modify_matches_snapshot(
    app_resources, monkeypatch
):
    monkeypatch.setattr(main, "APP_ENV", "development")
    monkeypatch.delenv("PREWARM", raising=False)
    frozen_now = _utc(2026, 12, 18, 12, 0)
    _freeze_clock_and_calendar(monkeypatch, frozen_now)
    provider = SnapshotProvider(
        [
            _provider_match(
                "PL",
                "2026-12-18T18:00:00Z",
                provider_id="401",
                home_name="Prewarm PL",
            ),
            _provider_match(
                "PD",
                "2026-12-18T20:00:00Z",
                provider_id="402",
                home_name="Prewarm PD",
            ),
        ]
    )
    provider.matches_gate = asyncio.Event()
    provider.matches_started = asyncio.Event()
    _install_provider_class(monkeypatch, provider)

    async with main.lifespan(main.app):
        app = main.app
        task = app.state.prewarm_task
        assert task is not None
        await asyncio.wait_for(provider.matches_started.wait(), timeout=1)

        sentinel = {"PL": [{"id": 999, "competition_code": "PL"}]}
        app.state.matches_snapshot = sentinel
        provider.matches_gate.set()
        await asyncio.wait_for(task, timeout=2)

        assert len(provider.match_calls) == 1
        assert app.state.matches_snapshot == sentinel


# ---------------------------------------------------------------------------
# 8. TTL des classements via GET /api/standings/PD
# ---------------------------------------------------------------------------


async def test_standings_pd_active_match_sets_300s_ttl(
    app_resources, monkeypatch
):
    frozen_now = _utc(2026, 12, 18, 18, 5)
    clock = _freeze_clock_and_calendar(monkeypatch, frozen_now)
    provider = FakeProvider()

    async with main.lifespan(main.app):
        app = main.app
        app.state.provider = provider
        app.state.matches_snapshot = {
            "PD": [_match_dict("2026-12-18T18:00:00Z", "IN_PLAY", "PD")],
            "PL": [_match_dict("2026-12-18T18:00:00Z", "IN_PLAY", "PL")],
        }
        async with _client_for(app) as client:
            response = await client.get(
                "/api/standings/PD", params={"season": 2026}
            )

        assert response.status_code == 200, response.text
        assert [code for code, _season in provider.standings_calls] == [
            "PD"
        ]
        entry = await app.state.cache.get("standings:PD:2026")
        assert entry is not None
        assert entry.stored_at == clock.now
        assert entry.expires_at - entry.stored_at == 300
        assert response.headers["X-Pitchside-Poll-After"] == "300"


async def test_standings_pd_ignores_other_competition_matches(
    app_resources, monkeypatch
):
    frozen_now = _utc(2026, 12, 18, 18, 5)
    clock = _freeze_clock_and_calendar(monkeypatch, frozen_now)
    provider = FakeProvider()

    async with main.lifespan(main.app):
        app = main.app
        app.state.provider = provider
        app.state.matches_snapshot = {
            "PL": [_match_dict("2026-12-18T18:00:00Z", "IN_PLAY", "PL")],
            "PD": [
                _match_dict("2026-12-20T18:00:00Z", "SCHEDULED", "PD")
            ],
        }
        async with _client_for(app) as client:
            response = await client.get(
                "/api/standings/PD", params={"season": 2026}
            )
            assert response.status_code == 200, response.text
            entry = await app.state.cache.get("standings:PD:2026")
            assert entry is not None
            assert entry.stored_at == clock.now
            assert entry.expires_at - entry.stored_at == 21600
            assert response.headers["X-Pitchside-Poll-After"] == "21600"

            # Même dans le seau PD, un match actif d'une autre compétition
            # est ignoré (filtrage par competition_code).
            app.state.matches_snapshot = {
                "PD": [
                    _match_dict("2026-12-18T18:05:00Z", "IN_PLAY", "PL")
                ]
            }
            second = await client.get(
                "/api/standings/PD", params={"season": 2025}
            )
            assert second.status_code == 200, second.text
            second_entry = await app.state.cache.get("standings:PD:2025")
            assert second_entry is not None
            assert second_entry.expires_at - second_entry.stored_at == 21600
            assert second.headers["X-Pitchside-Poll-After"] == "21600"


async def test_standings_pd_without_snapshot_entry_sets_1800s_ttl(
    app_resources, monkeypatch
):
    frozen_now = _utc(2026, 12, 18, 18, 5)
    clock = _freeze_clock_and_calendar(monkeypatch, frozen_now)
    provider = FakeProvider()

    async with main.lifespan(main.app):
        app = main.app
        app.state.provider = provider
        app.state.matches_snapshot = {
            "PL": [_match_dict("2026-12-18T18:00:00Z", "IN_PLAY", "PL")]
        }
        async with _client_for(app) as client:
            response = await client.get(
                "/api/standings/PD", params={"season": 2026}
            )

        assert response.status_code == 200, response.text
        entry = await app.state.cache.get("standings:PD:2026")
        assert entry is not None
        assert entry.stored_at == clock.now
        assert entry.expires_at - entry.stored_at == 1800
        assert response.headers["X-Pitchside-Poll-After"] == "1800"


# ---------------------------------------------------------------------------
# 9. Purge des deux caches (nouveau CacheStore + legacy TTLCache)
# ---------------------------------------------------------------------------


async def test_purge_loop_removes_expired_entries_in_both_caches(
    app_resources, monkeypatch
):
    _freeze_clock_and_calendar(monkeypatch, _utc(2026, 12, 18, 12, 0))

    async with main.lifespan(main.app):
        app = main.app
        legacy_cache = app.state.legacy_cache
        new_cache = app.state.cache

        await legacy_cache.set("legacy:expired", {"ok": False}, 0, 0)
        await new_cache.set("new:expired", {"ok": False}, 0, 0)
        assert await main._cache_entry_count(legacy_cache) == 1
        assert await main._cache_entry_count(new_cache) == 1

        round_task = asyncio.create_task(
            main.purge_loop(new_cache, 0, legacy_cache=legacy_cache),
            name="test-single-purge-round",
        )
        try:
            for _ in range(50):
                await asyncio.sleep(0)
                if (
                    await main._cache_entry_count(legacy_cache) == 0
                    and await main._cache_entry_count(new_cache) == 0
                ):
                    break
        finally:
            round_task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await round_task

        assert await main._cache_entry_count(legacy_cache) == 0
        assert await main._cache_entry_count(new_cache) == 0
        assert await legacy_cache.size() == 0
        assert await new_cache.get("new:expired") is None
        assert await legacy_cache.get("legacy:expired") is None


# ---------------------------------------------------------------------------
# 10. Arrêt propre : tâches multiples, tâche récalcitrante, shutting_down
# ---------------------------------------------------------------------------


async def test_shutdown_cancels_multiple_background_tasks_together(
    app_resources, monkeypatch
):
    monkeypatch.setattr(main, "APP_ENV", "development")
    monkeypatch.delenv("PREWARM", raising=False)
    frozen_now = _utc(2026, 12, 18, 17, 0)
    clock = _freeze_clock_and_calendar(monkeypatch, frozen_now)
    stale_value = _standings_cache_value("Stale FC")

    provider = FakeProvider()
    provider.matches_gate = asyncio.Event()
    provider.matches_started = asyncio.Event()
    provider.standings_gate = asyncio.Event()
    provider.standings_started = asyncio.Event()
    _install_provider_class(monkeypatch, provider)

    prewarm_task = None
    purge_task = None
    revalidate_tasks = []

    async with main.lifespan(main.app):
        app = main.app
        await asyncio.wait_for(provider.matches_started.wait(), timeout=1)
        prewarm_task = app.state.prewarm_task
        purge_task = app.state.purge_task
        assert prewarm_task is not None and not prewarm_task.done()
        assert purge_task is not None and not purge_task.done()

        cache_store = app.state.cache
        await cache_store.set("standings:PL:2026", stale_value, 1, 3600)
        await cache_store.set("standings:PD:2026", stale_value, 1, 3600)
        clock.advance(2)

        async with _client_for(app) as client:
            first = await asyncio.wait_for(
                client.get("/api/standings/PL", params={"season": 2026}),
                timeout=1,
            )
            second = await asyncio.wait_for(
                client.get("/api/standings/PD", params={"season": 2026}),
                timeout=1,
            )
        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        assert first.headers["X-Pitchside-Cache"] == "stale"
        assert second.headers["X-Pitchside-Cache"] == "stale"

        await asyncio.wait_for(provider.standings_started.wait(), timeout=1)
        for _ in range(50):
            revalidate_tasks = [
                task
                for task in app.state.revalidate_tasks
                if not task.done()
            ]
            if len(revalidate_tasks) >= 2:
                break
            await asyncio.sleep(0)
        assert len(revalidate_tasks) == 2

    assert prewarm_task.done()
    assert purge_task.done()
    assert all(task.done() for task in revalidate_tasks)
    assert prewarm_task.cancelled()
    assert purge_task.cancelled()
    assert all(task.cancelled() for task in revalidate_tasks)
    assert app.state.revalidate_tasks == set()
    assert app.state.deferred_cleanup_task is None
    assert app.state.unclosed_resources is None
    assert provider.closed is True


async def test_shutdown_stays_bounded_when_task_ignores_cancellation(
    app_resources, monkeypatch, caplog
):
    import logging

    monkeypatch.setattr(main, "BACKGROUND_STOP_TIMEOUT", 0.2)
    started = asyncio.Event()
    release = asyncio.Event()

    async def stubborn_worker():
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await release.wait()

    app = main.app
    with caplog.at_level(logging.CRITICAL, logger="pitchside"):
        async with main.lifespan(app):
            stubborn_task = asyncio.create_task(
                stubborn_worker(), name="test-stubborn-worker"
            )
            app.state.prewarm_task = stubborn_task
            await asyncio.wait_for(started.wait(), timeout=1)
            exit_started = time.perf_counter()
        elapsed = time.perf_counter() - exit_started
        cleanup_task = app.state.deferred_cleanup_task

    assert elapsed < 1.0
    assert app.state.shutting_down is True
    assert stubborn_task.done() is False
    assert cleanup_task is not None
    assert app.state.unclosed_resources is not None
    assert any(
        record.levelno == logging.CRITICAL
        and "n'ont pas répondu à l'annulation" in record.getMessage()
        for record in caplog.records
    )

    release.set()
    await asyncio.wait_for(stubborn_task, timeout=1)
    await asyncio.wait_for(cleanup_task, timeout=1)
    assert stubborn_task.done()
    assert cleanup_task.done()
    assert app.state.deferred_cleanup_task is None
    assert app.state.unclosed_resources is None


async def test_maybe_schedule_revalidation_is_noop_when_shutting_down(
    app_resources,
):
    async with main.lifespan(main.app):
        app = main.app
        app.state.shutting_down = True
        called = asyncio.Event()

        async def fetch_and_prepare():
            called.set()
            return _standings_cache_value("Fresh FC"), 60

        tasks_before = set(app.state.revalidate_tasks)
        assert tasks_before == set()

        await main._maybe_schedule_revalidation(
            app, "standings:PL:2026", fetch_and_prepare
        )
        assert app.state.revalidate_tasks == tasks_before
        for _ in range(5):
            await asyncio.sleep(0)
        assert not called.is_set()
