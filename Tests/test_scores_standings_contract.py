"""Tests de contrat /api/scores et /api/standings (sans réseau).

Même configuration que Tests/test_auth.py et Tests/test_audit_regressions.py :
variables d'environnement avant l'import de main, SQLite temporaire dans
tmp_path, TestClient dans un « with », réinitialisation de la limitation des
tentatives. Le fournisseur football-data.org est le vrai FootballDataProvider
branché sur httpx.MockTransport : aucune requête réseau, aucune vraie clé API.
"""

from __future__ import annotations

import asyncio
import copy
import os
import sys
import time
from datetime import datetime, timedelta, timezone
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
from fastapi.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402
from provider.football_data import FootballDataProvider  # noqa: E402

BASE_URL = "https://api.football-data.org/v4"
TEST_API_KEY = "test-key"  # clé factice, jamais une vraie clé API

# Ordre de enabled_competitions() : PL, CL, FL1, BL1, SA, DED, PD.
EXPECTED_COMPETITION_CODES = ["PL", "CL", "FL1", "BL1", "SA", "DED", "PD"]
EXPECTED_COMPETITION_IDS = ["2021", "2001", "2015", "2002", "2019", "2003", "2014"]

EXPOSE_HEADERS = {
    "x-pitchside-cache",
    "x-pitchside-updated-at",
    "x-pitchside-poll-after",
}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_scores_standings_contract_test.db"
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


_MISSING = object()


class FakeClock:
    """Horloge contrôlée partagée par main.py et cache.py via time.time."""

    def __init__(self, now: float) -> None:
        self.now = float(now)

    def time(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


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


def _assert_iso_utc(value):
    assert isinstance(value, str) and value, value
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None, value
    assert parsed.utcoffset() == timedelta(0), value


def _raw_match(
    fixture_id=1001,
    *,
    status="FINISHED",
    competition_id=2021,
    competition_code="PL",
    competition_name="Premier League",
    venue=_MISSING,
    utc_date="2026-12-18T20:00:00Z",
):
    match = {
        "id": fixture_id,
        "utcDate": utc_date,
        "status": status,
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
            "id": competition_id,
            "code": competition_code,
            "name": competition_name,
            "emblem": "https://example.test/competition.png",
        },
        "score": {"fullTime": {"home": 2, "away": 1}},
    }
    if venue is not _MISSING:
        match["venue"] = venue
    return match


def _standing_row(*, form=_MISSING):
    row = {
        "position": 1,
        "team": {
            "id": 1,
            "name": "Arsenal",
            "crest": "https://example.test/arsenal.png",
        },
        "playedGames": 17,
        "won": 12,
        "draw": 3,
        "lost": 2,
        "goalsFor": 35,
        "goalsAgainst": 14,
        "goalDifference": 21,
        "points": 39,
    }
    if form is not _MISSING:
        row["form"] = form
    return row


def _raw_standings(*, stage=_MISSING, form=_MISSING, table_type="TOTAL"):
    table = {"type": table_type, "table": [_standing_row(form=form)]}
    if stage is not _MISSING:
        table["stage"] = stage
    return {
        "competition": {
            "id": 2021,
            "code": "PL",
            "name": "Premier League",
            "emblem": "https://example.test/pl-emblem.png",
        },
        "standings": [table],
    }


# ---------------------------------------------------------------------------
# /api/scores : en-têtes de fraîcheur, Poll-After et exposition CORS
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("statuses", "expected_poll_after"),
    [
        pytest.param(["IN_PLAY"], "60", id="in-play"),
        pytest.param(["PAUSED"], "60", id="paused"),
        pytest.param(["FINISHED", "IN_PLAY"], None, id="mixed-with-in-play"),
        pytest.param(["FINISHED"], None, id="finished-only"),
        pytest.param(["SCHEDULED", "TIMED"], None, id="scheduled-only"),
        pytest.param([], "3600", id="no-match"),
    ],
)
def test_scores_headers_updated_at_and_poll_after(
    client, monkeypatch, statuses, expected_poll_after
):
    frozen_now = datetime(2026, 12, 18, 17, 55, tzinfo=timezone.utc)
    clock = FakeClock(frozen_now.timestamp())
    monkeypatch.setattr(time, "time", clock.time)

    matches = [
        _raw_match(
            fixture_id=1000 + index,
            status=status,
            utc_date=f"2026-12-18T{18 + index:02d}:00:00Z",
        )
        for index, status in enumerate(statuses)
    ]
    backend = _install_provider(client, {"/matches": {"matches": matches}})

    response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19"},
    )

    assert response.status_code == 200, response.text
    assert len(backend.requests) == 1
    if expected_poll_after is None:
        expected_ttl = main.compute_scores_ttl(matches, frozen_now)
        expected_poll_after = str(max(15, expected_ttl))
    assert response.headers["X-Pitchside-Poll-After"] == expected_poll_after
    _assert_iso_utc(response.headers["X-Pitchside-Updated-At"])
    assert response.headers["X-Pitchside-Cache"] == "fresh-or-hit"


def test_scores_exposes_three_headers_to_localhost_origin_cors(client):
    backend = _install_provider(
        client,
        {"/matches": {"matches": [_raw_match(status="IN_PLAY")]}},
    )

    response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19"},
        headers={"Origin": "http://localhost:5500"},
    )

    assert response.status_code == 200, response.text
    assert len(backend.requests) == 1
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5500"
    exposed_raw = response.headers.get("access-control-expose-headers", "")
    exposed = {
        item.strip().lower() for item in exposed_raw.split(",") if item.strip()
    }
    assert EXPOSE_HEADERS <= exposed, exposed_raw


# ---------------------------------------------------------------------------
# Appel fournisseur unique, catalogue et mapping DED
# ---------------------------------------------------------------------------


def test_scores_calls_provider_once_with_all_seven_competition_ids(client):
    backend = _install_provider(
        client,
        {"/matches": {"matches": [_raw_match()]}},
    )

    response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19"},
    )

    assert response.status_code == 200, response.text
    # Un seul appel HTTP fournisseur pour toutes les compétitions activées.
    assert len(backend.requests) == 1
    request = backend.requests[0]
    assert request.method == "GET"
    assert request.url.path == "/v4/matches"
    query = request.url.params
    assert query.get("dateFrom") == "2026-12-18"
    # Contrat fournisseur : dateTo est une borne exclusive (minuit UTC), le
    # provider envoie donc date_to + 1 jour pour couvrir le 19 inclus.
    assert query.get("dateTo") == "2026-12-20"
    competitions_param = query.get("competitions")
    assert competitions_param == ",".join(EXPECTED_COMPETITION_IDS)
    assert competitions_param.split(",") == EXPECTED_COMPETITION_IDS
    assert set(competitions_param.split(",")) == set(EXPECTED_COMPETITION_IDS)
    assert request.headers.get("X-Auth-Token") == TEST_API_KEY


def test_scores_season_param_does_not_change_provider_call_or_response(client):
    backend = _install_provider(
        client,
        {"/matches": {"matches": [_raw_match()]}},
    )

    r1 = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19", "season": 2024},
    )
    r2 = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19", "season": 2025},
    )

    assert r1.status_code == 200, r1.text
    assert r2.status_code == 200, r2.text
    # `season` est accepté mais ignoré : un seul appel fournisseur et une
    # seule entrée de cache partagée par les deux requêtes.
    assert len(backend.requests) == 1
    request = backend.requests[0]
    assert request.method == "GET"
    assert request.url.path == "/v4/matches"
    assert "season" not in request.url.params
    assert request.url.params.get("dateFrom") == "2026-12-18"
    # dateTo exclusif côté fournisseur : 19 inclus => dateTo = 2026-12-20.
    assert request.url.params.get("dateTo") == "2026-12-20"

    assert r1.headers["X-Pitchside-Cache"] == "fresh-or-hit"
    assert r2.headers["X-Pitchside-Cache"] == "fresh-or-hit"
    _assert_iso_utc(r1.headers["X-Pitchside-Updated-At"])
    _assert_iso_utc(r2.headers["X-Pitchside-Updated-At"])
    assert r1.headers["X-Pitchside-Updated-At"] == r2.headers["X-Pitchside-Updated-At"]
    entry = client.portal.call(
        client.app.state.cache.get, "matches:all:2026-12-18:2026-12-19:all"
    )
    assert entry is not None
    assert r1.json() == r2.json()


@pytest.mark.parametrize(
    ("date_from", "date_to", "expected_date_to"),
    [
        pytest.param("2026-12-26", "2026-12-26", "2026-12-27", id="single-day"),
        pytest.param("2026-12-18", "2026-12-25", "2026-12-26", id="seven-day"),
    ],
)
def test_scores_provider_query_uses_exclusive_date_to_plus_one(
    client, date_from, date_to, expected_date_to
):
    """Régression : /v4/matches traite dateTo comme une borne exclusive.

    Le contrat public /api/scores reste inclusif : pour une plage
    [from, to], le fournisseur doit recevoir dateFrom=from et
    dateTo=to + 1 jour (sinon une plage d'un seul jour renvoie 0 match).
    """
    backend = _install_provider(
        client,
        {"/matches": {"matches": [_raw_match(utc_date=f"{date_from}T20:00:00Z")]}},
    )

    response = client.get(
        "/api/scores",
        params={"from": date_from, "to": date_to},
    )

    assert response.status_code == 200, response.text
    assert len(backend.requests) == 1
    query = backend.requests[0].url.params
    assert query.get("dateFrom") == date_from
    assert query.get("dateTo") == expected_date_to


def test_scores_single_day_range_exposes_match_on_requested_day(client):
    """Régression : un match le jour demandé (from == to) reste exposé."""
    match = _raw_match(
        fixture_id=2626,
        utc_date="2026-12-26T20:00:00Z",
        competition_id=2021,
        competition_code="PL",
        competition_name="Premier League",
    )
    backend = _install_provider(client, {"/matches": {"matches": [match]}})

    response = client.get(
        "/api/scores",
        params={"from": "2026-12-26", "to": "2026-12-26"},
    )

    assert response.status_code == 200, response.text
    assert len(backend.requests) == 1
    query = backend.requests[0].url.params
    assert query.get("dateFrom") == "2026-12-26"
    assert query.get("dateTo") == "2026-12-27"

    body = response.json()
    assert len(body) == 1
    assert body[0]["competition_code"] == "PL"
    assert body[0]["date"] == "2026-12-26T20:00:00Z"
    assert body[0]["home_team"] == "Arsenal"
    assert body[0]["away_team"] == "Chelsea"


def test_scores_ded_match_returns_ded_league_id(client):
    payload = _raw_match(
        fixture_id=2003,
        competition_id=2003,
        competition_code="DED",
        competition_name="Eredivisie",
    )
    backend = _install_provider(client, {"/matches": {"matches": [payload]}})

    response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19"},
    )

    assert response.status_code == 200, response.text
    assert len(backend.requests) == 1
    body = response.json()
    assert len(body) == 1
    assert body[0]["competition_code"] == "DED"
    assert body[0]["league_id"] == 2003


def test_competitions_catalog_returns_expected_codes_without_ch(client):
    response = client.get("/api/competitions")

    assert response.status_code == 200, response.text
    codes = [item["code"] for item in response.json()]
    assert codes == EXPECTED_COMPETITION_CODES
    assert "CH" not in codes


# ---------------------------------------------------------------------------
# Champs optionnels : venue (scores), form et description (standings)
# ---------------------------------------------------------------------------


def test_scores_venue_is_value_when_present_and_null_when_absent(client):
    with_venue = _raw_match(fixture_id=1, venue="Emirates Stadium")
    without_venue = _raw_match(fixture_id=2)
    assert "venue" not in without_venue

    def route(request):
        date_from = request.url.params.get("dateFrom")
        if date_from == "2026-12-18":
            return {"matches": [with_venue]}
        if date_from == "2027-01-10":
            return {"matches": [without_venue]}
        raise AssertionError(f"dateFrom inattendue : {date_from}")

    backend = _install_provider(client, {"/matches": route})

    present_response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19"},
    )
    absent_response = client.get(
        "/api/scores",
        params={"from": "2027-01-10", "to": "2027-01-11"},
    )

    assert present_response.status_code == 200, present_response.text
    assert absent_response.status_code == 200, absent_response.text
    assert len(backend.requests) == 2
    assert present_response.json()[0]["venue"] == "Emirates Stadium"
    assert "venue" in absent_response.json()[0]
    assert absent_response.json()[0]["venue"] is None


def test_standings_form_and_description_values_then_null_then_empty(client):
    payload_values = _raw_standings(stage="REGULAR_SEASON", form="WWDLW")
    payload_missing = _raw_standings()  # ni stage sur le tableau ni form sur la ligne
    payload_no_total = _raw_standings(table_type="HOME")

    def route(request):
        season = request.url.params.get("season")
        payloads = {
            "2026": payload_values,
            "2025": payload_missing,
            "2024": payload_no_total,
        }
        if season not in payloads:
            raise AssertionError(f"season inattendue : {season}")
        return payloads[season]

    backend = _install_provider(
        client,
        {"/competitions/2021/standings": route},
    )

    values_response = client.get("/api/standings/PL", params={"season": 2026})
    missing_response = client.get("/api/standings/PL", params={"season": 2025})
    no_total_response = client.get("/api/standings/PL", params={"season": 2024})

    for response in (values_response, missing_response, no_total_response):
        assert response.status_code == 200, response.text
        assert response.headers["X-Pitchside-Cache"] == "fresh-or-hit"
    # Saisons distinctes => clés de cache distinctes => 3 appels fournisseur.
    assert len(backend.requests) == 3
    assert [request.url.params.get("season") for request in backend.requests] == [
        "2026",
        "2025",
        "2024",
    ]

    values_body = values_response.json()
    assert values_body["stale"] is False
    _assert_iso_utc(values_body["updated_at"])
    values_row = values_body["standings"][0]
    assert values_row["form"] == "WWDLW"
    assert values_row["description"] == "REGULAR_SEASON"

    missing_body = missing_response.json()
    assert missing_body["stale"] is False
    _assert_iso_utc(missing_body["updated_at"])
    missing_row = missing_body["standings"][0]
    assert "form" in missing_row and missing_row["form"] is None
    assert "description" in missing_row and missing_row["description"] is None

    no_total_body = no_total_response.json()
    assert no_total_body["standings"] == []
    assert no_total_body["stale"] is False
    _assert_iso_utc(no_total_body["updated_at"])


# ---------------------------------------------------------------------------
# Panne fournisseur : repli stale borné puis erreurs françaises exactes
# ---------------------------------------------------------------------------


def test_standings_serves_stale_data_when_provider_fails_after_success(
    client, monkeypatch
):
    calls = {"count": 0}
    payload = _raw_standings(stage="REGULAR_SEASON", form="WWDLW")

    def route(request):
        calls["count"] += 1
        if calls["count"] == 1:
            return payload
        return httpx.Response(500, json={"message": "upstream down"})

    frozen_now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    clock = FakeClock(frozen_now.timestamp())
    monkeypatch.setattr(time, "time", clock.time)

    backend = _install_provider(client, {"/competitions/2021/standings": route})

    first = client.get("/api/standings/PL", params={"season": 2026})
    assert first.status_code == 200, first.text
    assert first.headers["X-Pitchside-Cache"] == "fresh-or-hit"
    first_body = first.json()
    assert first_body["stale"] is False
    _assert_iso_utc(first_body["updated_at"])
    assert len(backend.requests) == 1

    cache_key = "standings:PL:2026"

    async def _make_entry_stale():
        cache_store = client.app.state.cache
        entry = await cache_store.get(cache_key)
        assert entry is not None
        # Entrée fraîche expirée, fenêtre stale encore ouverte.
        await cache_store.set(cache_key, entry.value, 1, 3600)

    client.portal.call(_make_entry_stale)
    clock.advance(2)

    second = client.get("/api/standings/PL", params={"season": 2026})
    _drain_revalidate_tasks(client)

    assert second.status_code == 200, second.text
    assert len(backend.requests) == 2
    assert second.headers["X-Pitchside-Cache"] == "stale"
    second_body = second.json()
    assert second_body["stale"] is True
    assert second_body["updated_at"] == first_body["updated_at"]
    assert second_body["season"] == first_body["season"] == 2026
    assert second_body["competition_logo"] == first_body["competition_logo"]
    assert second_body["standings"] == first_body["standings"]


def _http_500(request):
    return httpx.Response(500, json={"message": "upstream error"})


def _http_429(request):
    return httpx.Response(429, json={"message": "rate limited"})


def _http_403(request):
    return httpx.Response(403, json={"message": "access denied"})


def _timeout(request):
    raise httpx.TimeoutException("timeout", request=request)


@pytest.mark.parametrize(
    ("endpoint", "params", "failure", "expected_status", "expected_detail"),
    [
        pytest.param(
            "/api/standings/PL",
            {"season": 2026},
            _http_500,
            502,
            "Erreur du fournisseur football.",
            id="standings-http-500",
        ),
        pytest.param(
            "/api/scores",
            {"from": "2026-12-18", "to": "2026-12-19"},
            _http_429,
            503,
            "Limite temporaire du fournisseur atteinte.",
            id="scores-http-429",
        ),
        pytest.param(
            "/api/scores",
            {"from": "2026-12-18", "to": "2026-12-19"},
            _timeout,
            504,
            "Le fournisseur football ne répond pas à temps.",
            id="scores-timeout",
        ),
        pytest.param(
            "/api/standings/PL",
            {"season": 2026},
            _http_403,
            502,
            "Erreur du fournisseur football.",
            id="standings-http-403",
        ),
    ],
)
def test_provider_failure_without_cache_returns_exact_french_error(
    client, endpoint, params, failure, expected_status, expected_detail
):
    backend = _install_provider(
        client,
        {
            "/matches": failure,
            "/competitions/2021/standings": failure,
        },
    )

    response = client.get(endpoint, params=params)

    # Cache vide : un seul appel fournisseur, aucune donnée périmée à servir.
    assert len(backend.requests) == 1
    assert response.status_code == expected_status, response.text
    assert response.json() == {"detail": expected_detail}
