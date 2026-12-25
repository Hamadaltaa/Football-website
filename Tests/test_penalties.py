"""Tests des tirs au but (penalties) sans réseau.

Configuration identique à Tests/test_scores_standings_contract.py et
Tests/test_audit_regressions.py : variables d'environnement avant l'import de
main, SQLite temporaire dans tmp_path, TestClient dans un « with »,
réinitialisation de la limitation des tentatives. Le fournisseur
football-data.org est branché sur httpx.MockTransport : aucune requête réseau,
aucune vraie clé API.
"""

from __future__ import annotations

import copy
import os
import re
import sys
from pathlib import Path
from typing import Any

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
from fastapi.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402
from provider.football_data import (  # noqa: E402
    FootballDataProvider,
    split_shootout_score,
)

BASE_URL = "https://api.football-data.org/v4"
TEST_API_KEY = "test-key"  # clé factice, jamais une vraie clé API
SCORES_PARAMS = {"from": "2026-12-18", "to": "2026-12-19"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_penalties_test.db"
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


class _MockRecorder:
    """Transport httpx simulé : enregistre les appels et sert les routes."""

    def __init__(self, routes):
        self.routes = routes
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/v4/"):
            path = path[len("/v4"):]
        params = {}
        for key, value in request.url.params.multi_items():
            params[key] = int(value) if value.isdigit() else value
        self.calls.append((path, params))
        route = self.routes.get(path)
        if route is None:
            return httpx.Response(404, json={"detail": "not found"})
        if callable(route):
            route = route(request)
        if isinstance(route, httpx.Response):
            return route
        return httpx.Response(200, json=copy.deepcopy(route))


def _install_provider(client, routes):
    """Branche provider (scores) et client legacy (fixtures) sur MockTransport."""
    recorder = _MockRecorder(routes)
    transport = httpx.MockTransport(recorder)
    provider = FootballDataProvider(
        client=httpx.AsyncClient(transport=transport),
        base_url=BASE_URL,
        api_key=TEST_API_KEY,
        min_interval=0.0,
        max_retries=0,
    )
    api_client = main.FootballDataClient(
        httpx.AsyncClient(base_url=BASE_URL, transport=transport),
        main.APIRequestLimiter(0.0),
    )
    client.app.state.provider = provider
    client.app.state.api = api_client
    return recorder


def _raw_match(
    fixture_id: int = 1001,
    *,
    score: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": fixture_id,
        "utcDate": "2026-12-18T20:00:00Z",
        "status": "FINISHED",
        "matchday": 17,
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
        "competition": {
            "id": 2021,
            "code": "PL",
            "name": "Premier League",
            "emblem": "https://example.test/pl-emblem.png",
        },
        "score": score,
    }


SHOOTOUT_SCORE = {
    "duration": "PENALTY_SHOOTOUT",
    "fullTime": {"home": 7, "away": 6},
    "penalties": {"home": 6, "away": 5},
}
REGULAR_SCORE = {
    "duration": "REGULAR",
    "fullTime": {"home": 2, "away": 1},
}


def _assert_json_null_field(raw_text: str, field: str) -> None:
    """Vérifie que la clé est réellement sérialisée en `null` JSON."""
    assert re.search(rf'"{re.escape(field)}"\s*:\s*null', raw_text), raw_text


# ---------------------------------------------------------------------------
# 1. Tests unitaires de split_shootout_score()
# ---------------------------------------------------------------------------


def test_split_shootout_score_subtracts_penalties_when_shootout():
    score = {
        "duration": "PENALTY_SHOOTOUT",
        "fullTime": {"home": 7, "away": 6},
        "penalties": {"home": 6, "away": 5},
    }
    assert split_shootout_score(score) == (1, 1, 6, 5)


@pytest.mark.parametrize(
    "score",
    [
        pytest.param(
            {"duration": "REGULAR", "fullTime": {"home": 2, "away": 1}},
            id="regular-without-penalties",
        ),
        pytest.param(
            {
                "duration": "REGULAR",
                "fullTime": {"home": 2, "away": 1},
                "penalties": {"home": 7, "away": 6},
            },
            id="regular-with-penalties-ignored",
        ),
        pytest.param(
            {
                "duration": "EXTRA_TIME",
                "fullTime": {"home": 2, "away": 1},
                "penalties": {"home": 4, "away": 3},
            },
            id="extra-time-with-penalties-ignored",
        ),
        pytest.param(
            {"fullTime": {"home": 2, "away": 1}},
            id="duration-missing",
        ),
    ],
)
def test_split_shootout_score_keeps_full_time_without_shootout(score):
    assert split_shootout_score(score) == (2, 1, None, None)


@pytest.mark.parametrize(
    "score",
    [
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
            },
            id="penalties-absent",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": None,
            },
            id="penalties-null",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": "not-an-object",
            },
            id="penalties-not-object",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": {"home": "6", "away": 5},
            },
            id="penalty-home-string",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": {"home": 6, "away": "5"},
            },
            id="penalty-away-string",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": {"home": 6.0, "away": 5},
            },
            id="penalty-home-float",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": {"home": 6, "away": 5.0},
            },
            id="penalty-away-float",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": {"home": True, "away": 5},
            },
            id="penalty-home-bool",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": {"home": 6, "away": False},
            },
            id="penalty-away-bool",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": {"home": None, "away": 5},
            },
            id="penalty-home-null",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": {"away": 5},
            },
            id="penalty-home-missing",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": {},
            },
            id="penalties-empty",
        ),
    ],
)
def test_split_shootout_score_returns_none_without_fulltime_or_regular_time_when_penalties_invalid(score):
    assert split_shootout_score(score) == (None, None, None, None)


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        pytest.param(None, (None, None, None, None), id="score-none"),
        pytest.param({}, (None, None, None, None), id="score-empty-dict"),
        pytest.param("not-a-dict", (None, None, None, None), id="score-string"),
        pytest.param(42, (None, None, None, None), id="score-integer"),
        pytest.param([], (None, None, None, None), id="score-list"),
        pytest.param(
            {"duration": "PENALTY_SHOOTOUT"},
            (None, None, None, None),
            id="shootout-without-fulltime",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": None,
                "penalties": {"home": 6, "away": 5},
            },
            (None, None, 6, 5),
            id="fulltime-null",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": "7-6",
                "penalties": {"home": 6, "away": 5},
            },
            (None, None, 6, 5),
            id="fulltime-string",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7},
                "penalties": {"home": 6, "away": 5},
            },
            (None, None, 6, 5),
            id="fulltime-away-missing",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": None},
                "penalties": {"home": 6, "away": 5},
            },
            (None, None, 6, 5),
            id="fulltime-away-null",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": True, "away": False},
                "penalties": {"home": 6, "away": 5},
            },
            (None, None, 6, 5),
            id="fulltime-bool",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": "7", "away": "6"},
                "penalties": {"home": 6, "away": 5},
            },
            (None, None, 6, 5),
            id="fulltime-strings",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7.0, "away": 6.0},
                "penalties": {"home": 6, "away": 5},
            },
            (None, None, 6, 5),
            id="fulltime-floats",
        ),
        pytest.param(
            {"fullTime": {"home": 2, "away": 1}},
            (2, 1, None, None),
            id="fulltime-without-duration",
        ),
    ],
)
def test_split_shootout_score_never_crashes_on_missing_or_malformed_score(
    score, expected
):
    result = split_shootout_score(score)
    assert result == expected
    assert isinstance(result, tuple) and len(result) == 4


def test_split_shootout_score_negative_result_returns_none_without_regular_time():
    score = {
        "duration": "PENALTY_SHOOTOUT",
        "fullTime": {"home": 3, "away": 2},
        "penalties": {"home": 4, "away": 2},
    }
    assert split_shootout_score(score) == (None, None, 4, 2)


def test_split_shootout_score_negative_away_result_returns_none_without_regular_time():
    score = {
        "duration": "PENALTY_SHOOTOUT",
        "fullTime": {"home": 3, "away": 2},
        "penalties": {"home": 2, "away": 4},
    }
    assert split_shootout_score(score) == (None, None, 2, 4)


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": None,
            },
            (None, None, None, None),
            id="penalties-null-without-regular-time",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 7, "away": 6},
                "penalties": None,
                "regularTime": {"home": 1, "away": 1},
                "extraTime": {"home": 0, "away": 0},
            },
            (1, 1, None, None),
            id="penalties-null-with-regular-and-extra-time",
        ),
    ],
)
def test_split_shootout_score_penalties_null_uses_regular_time_or_none(
    score, expected
):
    assert split_shootout_score(score) == expected


@pytest.mark.parametrize(
    ("full_time", "penalties", "expected"),
    [
        pytest.param(
            {"home": 6, "away": 5},
            {"home": 6, "away": 5},
            (0, 0, 6, 5),
            id="adjusted-zero",
        ),
        pytest.param(
            {"home": 1, "away": 1},
            {"home": 0, "away": 0},
            (1, 1, 0, 0),
            id="penalties-zero",
        ),
        pytest.param(
            {"home": 0, "away": 0},
            {"home": 0, "away": 0},
            (0, 0, 0, 0),
            id="all-zero",
        ),
        pytest.param(
            {"home": 8, "away": 7},
            {"home": 6, "away": 5},
            (2, 2, 6, 5),
            id="fulltime-exceeds-penalties",
        ),
    ],
)
def test_split_shootout_score_zero_boundary_cases(full_time, penalties, expected):
    score = {
        "duration": "PENALTY_SHOOTOUT",
        "fullTime": full_time,
        "penalties": penalties,
    }
    assert split_shootout_score(score) == expected


# ---------------------------------------------------------------------------
# 2. Tests d'intégration : clés home_penalties / away_penalties toujours là
# ---------------------------------------------------------------------------


def test_scores_with_shootout_exposes_scores_and_penalties(client):
    payload = _raw_match(1001, score=SHOOTOUT_SCORE)
    recorder = _install_provider(client, {"/matches": {"matches": [payload]}})

    response = client.get("/api/scores", params=SCORES_PARAMS)

    assert response.status_code == 200, response.text
    assert len(recorder.calls) == 1
    body = response.json()
    assert isinstance(body, list) and len(body) == 1
    match = body[0]
    assert {"home_penalties", "away_penalties"} <= set(match)
    assert match["home_score"] == 1
    assert match["away_score"] == 1
    assert match["home_penalties"] == 6
    assert match["away_penalties"] == 5


def test_scores_without_shootout_exposes_null_penalties(client):
    payload = _raw_match(1002, score=REGULAR_SCORE)
    assert "penalties" not in REGULAR_SCORE
    recorder = _install_provider(client, {"/matches": {"matches": [payload]}})

    response = client.get("/api/scores", params=SCORES_PARAMS)

    assert response.status_code == 200, response.text
    assert len(recorder.calls) == 1
    body = response.json()
    assert isinstance(body, list) and len(body) == 1
    match = body[0]
    assert {"home_penalties", "away_penalties"} <= set(match)
    assert match["home_score"] == 2
    assert match["away_score"] == 1
    assert match["home_penalties"] is None
    assert match["away_penalties"] is None
    _assert_json_null_field(response.text, "home_penalties")
    _assert_json_null_field(response.text, "away_penalties")


def test_fixture_detail_with_shootout_exposes_scores_and_penalties(client):
    fixture_id = 12345
    payload = _raw_match(fixture_id, score=SHOOTOUT_SCORE)
    recorder = _install_provider(client, {f"/matches/{fixture_id}": payload})

    response = client.get(f"/api/fixtures/{fixture_id}")

    assert response.status_code == 200, response.text
    assert recorder.calls == [(f"/matches/{fixture_id}", {})]
    match = response.json()
    assert match["id"] == fixture_id
    assert {"home_penalties", "away_penalties"} <= set(match)
    assert match["home_score"] == 1
    assert match["away_score"] == 1
    assert match["home_penalties"] == 6
    assert match["away_penalties"] == 5


def test_fixture_detail_without_shootout_exposes_null_penalties(client):
    fixture_id = 12346
    payload = _raw_match(fixture_id, score=REGULAR_SCORE)
    recorder = _install_provider(client, {f"/matches/{fixture_id}": payload})

    response = client.get(f"/api/fixtures/{fixture_id}")

    assert response.status_code == 200, response.text
    assert recorder.calls == [(f"/matches/{fixture_id}", {})]
    match = response.json()
    assert match["id"] == fixture_id
    assert {"home_penalties", "away_penalties"} <= set(match)
    assert match["home_score"] == 2
    assert match["away_score"] == 1
    assert match["home_penalties"] is None
    assert match["away_penalties"] is None
    _assert_json_null_field(response.text, "home_penalties")
    _assert_json_null_field(response.text, "away_penalties")
