"""Tests de contrat /api/teams (détail équipe et matchs d'équipe), sans réseau.

Même configuration que Tests/test_scores_standings_contract.py : variables
d'environnement avant l'import de main, SQLite temporaire dans tmp_path,
TestClient dans un « with », réinitialisation de la limitation des tentatives.
Le fournisseur football-data.org est le vrai FootballDataProvider branché sur
httpx.MockTransport : aucune requête réseau, aucune vraie clé API.
"""

from __future__ import annotations

import asyncio
import copy
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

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
from provider.football_data import FootballDataProvider  # noqa: E402

BASE_URL = "https://api.football-data.org/v4"
TEST_API_KEY = "test-key"  # clé factice, jamais une vraie clé API

EXPECTED_TEAM_KEYS = {
    "id",
    "name",
    "short_name",
    "logo",
    "country",
    "founded",
    "stadium",
    "website",
    "coach",
    "coach_nationality",
    "colors",
    "squad",
}

EXPECTED_PLAYER_KEYS = {"id", "name", "position", "nationality"}

EXPECTED_MATCH_KEYS = {
    "id",
    "date",
    "timestamp",
    "competition",
    "competition_code",
    "competition_logo",
    "league_id",
    "country",
    "round",
    "home_team",
    "away_team",
    "home_logo",
    "away_logo",
    "home_team_id",
    "away_team_id",
    "home_score",
    "away_score",
    "home_penalties",
    "away_penalties",
    "status",
    "status_label",
    "status_long",
    "elapsed",
    "venue",
}

CASABLANCA_TZ = ZoneInfo("Africa/Casablanca")
FROZEN_NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
FROZEN_TODAY = FROZEN_NOW.astimezone(CASABLANCA_TZ).date()
EXPECTED_DATE_FROM = FROZEN_TODAY.isoformat()
# Le provider ajoute +1 jour (borne dateTo exclusive) aux 60 jours demandés.
EXPECTED_DATE_TO = (FROZEN_TODAY + timedelta(days=61)).isoformat()
TEAM_MATCHES_CACHE_KEY = (
    f"team:123:matches:{FROZEN_TODAY}:{FROZEN_TODAY + timedelta(days=60)}"
)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_teams_contract_test.db"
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


class FakeClock:
    """Horloge contrôlée partagée par main.py et cache.py via time.time."""

    def __init__(self, now: float) -> None:
        self.now = float(now)

    def time(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _freeze_clock(monkeypatch, frozen_now: datetime = FROZEN_NOW) -> FakeClock:
    """Fige time.time() et le datetime.now() de main.py sur frozen_now."""
    clock = FakeClock(frozen_now.timestamp())
    monkeypatch.setattr(time, "time", clock.time)

    class _FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return frozen_now.replace(tzinfo=None)
            return frozen_now.astimezone(tz)

    monkeypatch.setattr(main, "datetime", _FixedDateTime)
    return clock


def _drain_revalidate_tasks(client) -> None:
    """Attend la fin des tâches de revalidation lancées en arrière-plan."""
    app = client.app

    async def _drain() -> None:
        while True:
            pending = [
                task
                for task in list(getattr(app.state, "revalidate_tasks", set()))
                if not task.done()
            ]
            if not pending:
                return
            await asyncio.gather(*pending, return_exceptions=True)

    client.portal.call(_drain)


class _MockBackend:
    """Transport httpx simulé : enregistre les requêtes et sert les routes."""

    def __init__(self, routes):
        self.routes = routes
        self.requests: list[httpx.Request] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path.startswith("/v4/"):
            path = path[len("/v4"):]
        route = self.routes.get(path)
        if route is None:
            return httpx.Response(404, json={"detail": "not found"})
        if callable(route):
            route = route(request)
        if isinstance(route, httpx.Response):
            return route
        return httpx.Response(200, json=copy.deepcopy(route))


def _install_provider(client, routes, *, max_retries=0):
    backend = _MockBackend(routes)
    transport = httpx.MockTransport(backend)
    provider = FootballDataProvider(
        client=httpx.AsyncClient(transport=transport),
        base_url=BASE_URL,
        api_key=TEST_API_KEY,
        min_interval=0.0,
        max_retries=max_retries,
    )
    client.app.state.provider = provider
    return backend


def _raw_club(team_id=123, **overrides):
    club = {
        "id": team_id,
        "name": "Arsenal",
        "shortName": "Arsenal FC",
        "crest": "https://example.test/arsenal-crest.png",
        "area": {"name": "England"},
        "founded": 1886,
        "venue": "Emirates Stadium",
        "website": "https://www.arsenal.com",
        "coach": {"name": "Coach Test", "nationality": "Spain"},
        "clubColors": "Red / White",
        "squad": [
            {
                "id": 501,
                "name": "Player One",
                "position": "Goalkeeper",
                "nationality": "England",
            },
        ],
    }
    club.update(overrides)
    return club


def _raw_team_match(
    fixture_id=3001,
    *,
    status="FINISHED",
    utc_date="2026-12-28T20:00:00Z",
    competition_id=2021,
    competition_code="PL",
    competition_name="Premier League",
):
    return {
        "id": fixture_id,
        "utcDate": utc_date,
        "status": status,
        "matchday": 18,
        "minute": 90,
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
            "id": competition_id,
            "code": competition_code,
            "name": competition_name,
            "emblem": "https://example.test/competition.png",
        },
        "score": {"fullTime": {"home": 2, "away": 1}},
        "venue": "Emirates Stadium",
    }


def _make_cache_entry_stale(client, cache_key: str, clock: FakeClock) -> None:
    """Force une entrée de cache à expirer tout en restant dans la fenêtre stale."""

    async def _expire() -> None:
        cache_store = client.app.state.cache
        entry = await cache_store.get(cache_key)
        assert entry is not None
        await cache_store.set(cache_key, entry.value, 1, 3600)

    client.portal.call(_expire)
    clock.advance(2)


# ---------------------------------------------------------------------------
# GET /api/teams/{id} : contrat de réponse
# ---------------------------------------------------------------------------


def test_team_detail_returns_all_contract_fields_with_values(client):
    payload = _raw_club()
    backend = _install_provider(client, {"/teams/123": payload})

    response = client.get("/api/teams/123")

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body.keys()) == EXPECTED_TEAM_KEYS
    assert body == {
        "id": 123,
        "name": "Arsenal",
        "short_name": "Arsenal FC",
        "logo": "https://example.test/arsenal-crest.png",
        "country": "England",
        "founded": 1886,
        "stadium": "Emirates Stadium",
        "website": "https://www.arsenal.com",
        "coach": "Coach Test",
        "coach_nationality": "Spain",
        "colors": "Red / White",
        "squad": [
            {
                "id": 501,
                "name": "Player One",
                "position": "Goalkeeper",
                "nationality": "England",
            }
        ],
    }
    assert [set(player.keys()) for player in body["squad"]] == [EXPECTED_PLAYER_KEYS]
    assert len(backend.requests) == 1
    request = backend.requests[0]
    assert request.method == "GET"
    assert request.url.path == "/v4/teams/123"
    assert request.headers.get("X-Auth-Token") == TEST_API_KEY


def test_team_detail_missing_provider_fields_still_returned_as_null_and_empty_squad(
    client,
):
    payload = {"id": 456, "name": "Club Minimal"}
    _install_provider(client, {"/teams/456": payload})

    response = client.get("/api/teams/456")

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body.keys()) == EXPECTED_TEAM_KEYS
    assert body == {
        "id": 456,
        "name": "Club Minimal",
        "short_name": None,
        "logo": None,
        "country": None,
        "founded": None,
        "stadium": None,
        "website": None,
        "coach": None,
        "coach_nationality": None,
        "colors": None,
        "squad": [],
    }


def test_team_detail_squad_players_expose_keys_even_when_optionals_missing(client):
    payload = _raw_club(
        squad=[
            {"id": 501, "name": "Player Minimal"},
            {
                "id": 502,
                "name": "Player Full",
                "position": "Midfield",
                "nationality": "France",
            },
        ]
    )
    _install_provider(client, {"/teams/123": payload})

    response = client.get("/api/teams/123")

    assert response.status_code == 200, response.text
    squad = response.json()["squad"]
    assert squad == [
        {"id": 501, "name": "Player Minimal", "position": None, "nationality": None},
        {
            "id": 502,
            "name": "Player Full",
            "position": "Midfield",
            "nationality": "France",
        },
    ]
    assert [set(player.keys()) for player in squad] == [
        EXPECTED_PLAYER_KEYS,
        EXPECTED_PLAYER_KEYS,
    ]


def test_team_detail_no_photo_key_in_team_or_players(client):
    payload = _raw_club(
        photo="https://example.test/team-photo.png",
        squad=[
            {
                "id": 501,
                "name": "Player One",
                "position": "Goalkeeper",
                "nationality": "England",
                "photo": "https://example.test/player-photo.png",
            }
        ],
    )
    _install_provider(client, {"/teams/123": payload})

    response = client.get("/api/teams/123")

    assert response.status_code == 200, response.text
    body = response.json()
    assert "photo" not in body
    assert set(body.keys()) == EXPECTED_TEAM_KEYS
    for player in body["squad"]:
        assert "photo" not in player
        assert set(player.keys()) == EXPECTED_PLAYER_KEYS


@pytest.mark.parametrize(
    ("crest", "expected_logo"),
    [
        pytest.param(
            "http://example.test/crest.png", None, id="http-refused"
        ),
        pytest.param("/images/crest.png", None, id="relative-root"),
        pytest.param("images/crest.png", None, id="relative-path"),
        pytest.param("//example.test/crest.png", None, id="protocol-relative"),
        pytest.param("javascript:alert(1)", None, id="javascript-scheme"),
        pytest.param("not a url", None, id="malformed"),
        pytest.param("https://", None, id="https-without-host"),
        pytest.param(
            "https://example.test/crest.png",
            "https://example.test/crest.png",
            id="valid-https",
        ),
    ],
)
def test_team_detail_logo_only_kept_when_valid_https(client, crest, expected_logo):
    payload = _raw_club(crest=crest)
    _install_provider(client, {"/teams/123": payload})

    response = client.get("/api/teams/123")

    assert response.status_code == 200, response.text
    assert response.json()["logo"] == expected_logo


@pytest.mark.parametrize(
    ("website", "expected_website"),
    [
        pytest.param("javascript:alert(1)", None, id="javascript-scheme"),
        pytest.param("ftp://example.test/club", None, id="ftp-scheme"),
        pytest.param("/club", None, id="relative-root"),
        pytest.param("//example.test/club", None, id="protocol-relative"),
        pytest.param("example.test", None, id="no-scheme"),
        pytest.param("https://", None, id="https-without-host"),
        pytest.param(
            "http://example.test/club",
            "http://example.test/club",
            id="valid-http",
        ),
        pytest.param(
            "https://example.test/club",
            "https://example.test/club",
            id="valid-https",
        ),
    ],
)
def test_team_detail_website_only_kept_when_valid_http_or_https(
    client, website, expected_website
):
    payload = _raw_club(website=website)
    _install_provider(client, {"/teams/123": payload})

    response = client.get("/api/teams/123")

    assert response.status_code == 200, response.text
    assert response.json()["website"] == expected_website


# ---------------------------------------------------------------------------
# GET /api/teams/{id}/matches : contrat de réponse et appel fournisseur
# ---------------------------------------------------------------------------


def test_team_matches_item_has_same_keys_and_values_as_scores(client, monkeypatch):
    _freeze_clock(monkeypatch)
    raw_match = _raw_team_match()
    backend = _install_provider(
        client,
        {
            "/matches": {"matches": [raw_match]},
            "/teams/123/matches": {"matches": [raw_match]},
        },
    )

    scores_response = client.get(
        "/api/scores",
        params={"from": "2026-12-28", "to": "2026-12-28"},
    )
    team_response = client.get("/api/teams/123/matches")

    assert scores_response.status_code == 200, scores_response.text
    assert team_response.status_code == 200, team_response.text
    scores_rows = scores_response.json()
    team_rows = team_response.json()
    assert len(scores_rows) == 1
    assert len(team_rows) == 1

    scores_row = scores_rows[0]
    team_row = team_rows[0]
    assert set(scores_row.keys()) == EXPECTED_MATCH_KEYS
    assert set(team_row.keys()) == EXPECTED_MATCH_KEYS
    assert set(team_row.keys()) == set(scores_row.keys())
    assert team_row == scores_row
    assert len(backend.requests) == 2


def test_team_matches_provider_query_uses_exclusive_date_to_plus_one(
    client, monkeypatch
):
    _freeze_clock(monkeypatch)
    backend = _install_provider(
        client,
        {"/teams/123/matches": {"matches": [_raw_team_match()]}},
    )

    response = client.get("/api/teams/123/matches")

    assert response.status_code == 200, response.text
    assert len(backend.requests) == 1
    request = backend.requests[0]
    assert request.method == "GET"
    assert request.url.path == "/v4/teams/123/matches"
    query = request.url.params
    assert query.get("dateFrom") == EXPECTED_DATE_FROM
    # Borne dateTo exclusive côté fournisseur : date du jour + 60 j + 1 j.
    assert query.get("dateTo") == EXPECTED_DATE_TO
    assert request.headers.get("X-Auth-Token") == TEST_API_KEY


def test_team_matches_empty_provider_list_returns_200_empty_list(client, monkeypatch):
    _freeze_clock(monkeypatch)
    backend = _install_provider(
        client,
        {"/teams/123/matches": {"matches": []}},
    )

    response = client.get("/api/teams/123/matches")

    assert response.status_code == 200, response.text
    assert response.json() == []
    assert len(backend.requests) == 1


def test_team_matches_status_label_localized_per_lang(client, monkeypatch):
    _freeze_clock(monkeypatch)
    raw_matches = [
        _raw_team_match(
            fixture_id=3001,
            status="FINISHED",
            utc_date="2026-12-28T20:00:00Z",
        ),
        _raw_team_match(
            fixture_id=3002,
            status="SCHEDULED",
            utc_date="2026-12-29T20:00:00Z",
        ),
        _raw_team_match(
            fixture_id=3003,
            status="IN_PLAY",
            utc_date="2026-12-27T20:00:00Z",
        ),
    ]
    backend = _install_provider(
        client,
        {"/teams/123/matches": {"matches": raw_matches}},
    )

    expected_by_lang = {
        "fr": {
            "FINISHED": "Terminé",
            "SCHEDULED": "À venir",
            "IN_PLAY": "En cours",
        },
        "en": {
            "FINISHED": "Finished",
            "SCHEDULED": "Scheduled",
            "IN_PLAY": "In play",
        },
        "ar": {
            "FINISHED": "انتهت",
            "SCHEDULED": "مجدول",
            "IN_PLAY": "جاري",
        },
    }

    for lang, expected_labels in expected_by_lang.items():
        response = client.get("/api/teams/123/matches", params={"lang": lang})
        assert response.status_code == 200, response.text
        labels = {
            row["status"]: row["status_label"] for row in response.json()
        }
        assert labels == expected_labels, lang

    # La langue ne change pas la clé de cache : un seul appel fournisseur.
    assert len(backend.requests) == 1


# ---------------------------------------------------------------------------
# Erreurs : validation, club inconnu, quota et panne fournisseur
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "endpoint",
    [
        pytest.param("/api/teams/0", id="team-detail"),
        pytest.param("/api/teams/0/matches", id="team-matches"),
    ],
)
def test_team_id_zero_returns_422_without_provider_call(client, endpoint):
    backend = _install_provider(client, {})

    response = client.get(endpoint)

    assert response.status_code == 422, response.text
    assert backend.requests == []


@pytest.mark.parametrize(
    ("endpoint", "provider_path", "expected_detail"),
    [
        pytest.param(
            "/api/teams/999999",
            "/teams/999999",
            "Équipe introuvable.",
            id="team-detail",
        ),
        pytest.param(
            "/api/teams/999999/matches",
            "/teams/999999/matches",
            "Ressource introuvable.",
            id="team-matches",
        ),
    ],
)
def test_team_unknown_club_returns_404_with_exact_detail(
    client, endpoint, provider_path, expected_detail
):
    def not_found(request):
        return httpx.Response(404, json={"message": "not found"})

    backend = _install_provider(client, {provider_path: not_found})

    response = client.get(endpoint)

    assert len(backend.requests) == 1
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": expected_detail}


@pytest.mark.parametrize(
    ("endpoint", "provider_path"),
    [
        pytest.param("/api/teams/123", "/teams/123", id="team-detail"),
        pytest.param(
            "/api/teams/123/matches", "/teams/123/matches", id="team-matches"
        ),
    ],
)
@pytest.mark.parametrize(
    ("provider_status", "expected_status", "expected_detail"),
    [
        pytest.param(
            429,
            503,
            "Limite temporaire du fournisseur atteinte.",
            id="quota-429",
        ),
        pytest.param(
            500,
            502,
            "Erreur du fournisseur football.",
            id="provider-500",
        ),
    ],
)
def test_team_provider_failure_maps_to_exact_error(
    client,
    endpoint,
    provider_path,
    provider_status,
    expected_status,
    expected_detail,
):
    def failure(request):
        return httpx.Response(provider_status, json={"message": "upstream"})

    backend = _install_provider(client, {provider_path: failure})

    response = client.get(endpoint)

    assert len(backend.requests) == 1
    assert response.status_code == expected_status, response.text
    assert response.json() == {"detail": expected_detail}


# ---------------------------------------------------------------------------
# Cache : requêtes répétées, club inconnu et repli sur données périmées
# ---------------------------------------------------------------------------


def test_team_detail_two_requests_use_single_provider_call(client, monkeypatch):
    _freeze_clock(monkeypatch)
    backend = _install_provider(client, {"/teams/123": _raw_club()})

    first = client.get("/api/teams/123")
    second = client.get("/api/teams/123")

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json() == second.json()
    assert first.headers["X-Pitchside-Cache"] == "fresh-or-hit"
    assert second.headers["X-Pitchside-Cache"] == "fresh-or-hit"
    assert len(backend.requests) == 1


def test_team_detail_unknown_club_is_cached_with_single_provider_call(
    client, monkeypatch
):
    _freeze_clock(monkeypatch)

    def not_found(request):
        return httpx.Response(404, json={"message": "not found"})

    backend = _install_provider(client, {"/teams/999999": not_found})

    first = client.get("/api/teams/999999")
    second = client.get("/api/teams/999999")

    for response in (first, second):
        assert response.status_code == 404, response.text
        assert response.json() == {"detail": "Équipe introuvable."}
    assert len(backend.requests) == 1


def test_team_matches_two_requests_use_single_provider_call(client, monkeypatch):
    _freeze_clock(monkeypatch)
    payload = {"matches": [_raw_team_match()]}
    backend = _install_provider(client, {"/teams/123/matches": payload})

    first = client.get("/api/teams/123/matches")
    second = client.get("/api/teams/123/matches")

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json() == second.json()
    assert first.headers["X-Pitchside-Cache"] == "fresh-or-hit"
    assert second.headers["X-Pitchside-Cache"] == "fresh-or-hit"
    assert len(backend.requests) == 1


def test_team_detail_serves_stale_data_when_provider_fails_after_success(
    client, monkeypatch
):
    clock = _freeze_clock(monkeypatch)
    calls = {"count": 0}

    def route(request):
        calls["count"] += 1
        if calls["count"] == 1:
            return _raw_club()
        return httpx.Response(500, json={"message": "upstream down"})

    backend = _install_provider(client, {"/teams/123": route})

    first = client.get("/api/teams/123")
    assert first.status_code == 200, first.text
    assert first.headers["X-Pitchside-Cache"] == "fresh-or-hit"
    first_body = first.json()
    first_updated_at = first.headers["X-Pitchside-Updated-At"]
    assert len(backend.requests) == 1

    _make_cache_entry_stale(client, "team:123", clock)

    second = client.get("/api/teams/123")
    _drain_revalidate_tasks(client)

    assert second.status_code == 200, second.text
    assert second.headers["X-Pitchside-Cache"] == "stale"
    assert second.headers["X-Pitchside-Updated-At"] == first_updated_at
    assert second.json() == first_body
    # 1er appel réussi + 1 tentative de revalidation en arrière-plan (500).
    assert len(backend.requests) == 2


def test_team_matches_serves_stale_data_when_provider_fails_after_success(
    client, monkeypatch
):
    clock = _freeze_clock(monkeypatch)
    calls = {"count": 0}

    def route(request):
        calls["count"] += 1
        if calls["count"] == 1:
            return {"matches": [_raw_team_match()]}
        return httpx.Response(500, json={"message": "upstream down"})

    backend = _install_provider(client, {"/teams/123/matches": route})

    first = client.get("/api/teams/123/matches")
    assert first.status_code == 200, first.text
    assert first.headers["X-Pitchside-Cache"] == "fresh-or-hit"
    first_body = first.json()
    first_updated_at = first.headers["X-Pitchside-Updated-At"]
    assert len(backend.requests) == 1

    _make_cache_entry_stale(client, TEAM_MATCHES_CACHE_KEY, clock)

    second = client.get("/api/teams/123/matches")
    _drain_revalidate_tasks(client)

    assert second.status_code == 200, second.text
    assert second.headers["X-Pitchside-Cache"] == "stale"
    assert second.headers["X-Pitchside-Updated-At"] == first_updated_at
    assert second.json() == first_body
    # 1er appel réussi + 1 tentative de revalidation en arrière-plan (500).
    assert len(backend.requests) == 2
