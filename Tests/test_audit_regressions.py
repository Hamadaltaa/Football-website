"""Tests de non-régression des corrections de l'audit Pitchside (sans réseau).

Réutilise exactement la méthode de configuration de Tests/test_auth.py :
variables d'environnement avant l'import de main, SQLite temporaire dans
tmp_path, TestClient dans un « with », réinitialisation de la limitation
des tentatives. Le fournisseur football-data.org est simulé par un
FakeProvider installé sur app.state.api : aucun appel réseau réel.
"""

from __future__ import annotations

import copy
import os
import sys
from datetime import datetime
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

from fastapi.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_audit_test.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path.as_posix()}")
    monkeypatch.setattr(main, "APP_ENV", "test")

    db.dispose_engine()
    with auth._rate_limit_lock:
        auth._login_failures.clear()

    try:
        with TestClient(main.app) as test_client:
            yield test_client
    finally:
        db.dispose_engine()
        with auth._rate_limit_lock:
            auth._login_failures.clear()


class FakeProvider:
    """Fournisseur football-data.org simulé : aucune requête réseau."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    async def get(self, endpoint, params=None):
        self.calls.append((endpoint, dict(params or {})))
        return copy.deepcopy(self.responses[endpoint])


def _install_provider(client, responses):
    provider = FakeProvider(responses)
    client.app.state.api = provider
    return provider


LOGO_KEYS = frozenset(
    {
        "home_logo",
        "away_logo",
        "team_logo",
        "crest",
        "logo",
        "badge",
        "emblem",
        "flag",
    }
)


def _normalize_key(key):
    """Normalise une clé JSON en minuscules (comparaison insensible à la casse)."""
    return key.lower()


def _collect_keys(value, keys):
    if isinstance(value, dict):
        for key, child in value.items():
            keys.add(_normalize_key(key))
            _collect_keys(child, keys)
    elif isinstance(value, list):
        for child in value:
            _collect_keys(child, keys)
    return keys


def _all_keys(value):
    return _collect_keys(value, set())


def _match_payload(fixture_id: int = 12345) -> dict:
    return {
        "id": fixture_id,
        "utcDate": "2026-12-18T20:00:00Z",
        "status": "FINISHED",
        "matchday": 17,
        "venue": "Emirates Stadium",
        "homeTeam": {
            "id": 1,
            "name": "Arsenal",
            "crest": "https://example.test/arsenal.png",
        },
        "awayTeam": {
            "id": 2,
            "name": "Chelsea",
            "crest": "https://example.test/chelsea.png",
        },
        "competition": {"id": 2021, "code": "PL", "name": "Premier League"},
        "score": {"fullTime": {"home": 2, "away": 1}},
    }


def _standings_payload() -> dict:
    return {
        "standings": [
            {
                "type": "TOTAL",
                "stage": "REGULAR_SEASON",
                "table": [
                    {
                        "position": 1,
                        "team": {
                            "id": 1,
                            "name": "Arsenal",
                            "crest": "https://example.test/a.png",
                        },
                        "playedGames": 17,
                        "won": 12,
                        "draw": 3,
                        "lost": 2,
                        "goalsFor": 35,
                        "goalsAgainst": 14,
                        "goalDifference": 21,
                        "points": 39,
                        "form": "WWDLW",
                    }
                ],
            }
        ]
    }


# ---------------------------------------------------------------------------
# 1. current_season : nouvelle saison à partir de juillet
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        pytest.param(datetime(2026, 12, 19), 2026, id="december-2026"),
        pytest.param(datetime(2026, 7, 1), 2026, id="july-1st-2026"),
        pytest.param(datetime(2026, 6, 30), 2025, id="june-30th-2026"),
        pytest.param(datetime(2026, 3, 15), 2025, id="march-15th-2026"),
        pytest.param(datetime(2027, 1, 1), 2026, id="january-1st-2027"),
    ],
)
def test_current_season_switches_in_july(now, expected):
    assert main.current_season(now) == expected


# ---------------------------------------------------------------------------
# 2. Zéro logo exposé dans les réponses normalisées
# ---------------------------------------------------------------------------


def test_scores_response_contains_no_logo_keys(client):
    provider = _install_provider(client, {"/matches": {"matches": [_match_payload()]}})

    response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19"},
    )

    assert response.status_code == 200, response.text
    assert provider.calls == [
        ("/matches", {"dateFrom": "2026-12-18", "dateTo": "2026-12-19"})
    ]
    body = response.json()
    assert isinstance(body, list) and body
    assert LOGO_KEYS.isdisjoint(_all_keys(body))


def test_fixture_detail_response_contains_no_logo_keys(client):
    payload = _match_payload(fixture_id=12345)
    provider = _install_provider(client, {"/matches/12345": payload})

    response = client.get("/api/fixtures/12345")

    assert response.status_code == 200, response.text
    assert provider.calls == [("/matches/12345", {})]
    body = response.json()
    assert body["id"] == 12345
    assert LOGO_KEYS.isdisjoint(_all_keys(body))


def test_standings_response_contains_no_logo_keys(client):
    provider = _install_provider(
        client,
        {"/competitions/2021/standings": _standings_payload()},
    )

    response = client.get("/api/standings/PL", params={"season": 2026})

    assert response.status_code == 200, response.text
    assert provider.calls == [("/competitions/2021/standings", {"season": 2026})]
    body = response.json()
    assert body["season"] == 2026
    assert body["standings"]
    assert LOGO_KEYS.isdisjoint(_all_keys(body))


# ---------------------------------------------------------------------------
# 3. Classements sans season : current_season() + clé de cache saisonnière
# ---------------------------------------------------------------------------


def test_standings_without_season_uses_current_season_and_cache_key(
    client, monkeypatch
):
    monkeypatch.setattr(main, "current_season", lambda: 2031)
    provider = _install_provider(
        client,
        {"/competitions/2021/standings": _standings_payload()},
    )

    response = client.get("/api/standings/PL")

    assert response.status_code == 200, response.text
    assert provider.calls == [("/competitions/2021/standings", {"season": 2031})]
    assert response.json()["season"] == 2031
    assert "standings:PL:2031" in client.app.state.cache._items


# ---------------------------------------------------------------------------
# 4. Cache /api/scores : live et non-live ne partagent jamais l'entrée
# ---------------------------------------------------------------------------


def test_scores_live_and_non_live_use_distinct_provider_calls_and_cache_keys(client):
    provider = _install_provider(
        client,
        {"/matches": {"matches": [_match_payload()]}},
    )

    live_response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19", "live": "true"},
    )
    regular_response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19", "live": "false"},
    )

    assert live_response.status_code == 200, live_response.text
    assert regular_response.status_code == 200, regular_response.text

    assert len(provider.calls) == 2
    assert provider.calls == [
        ("/matches", {"status": "LIVE"}),
        ("/matches", {"dateFrom": "2026-12-18", "dateTo": "2026-12-19"}),
    ]
    assert set(client.app.state.cache._items) == {
        "matches:all:2026-12-18:2026-12-19:all:live",
        "matches:all:2026-12-18:2026-12-19:all:all",
    }
