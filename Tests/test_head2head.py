"""Tests de contrat head2head (provider + GET /api/fixtures/{id}/h2h), sans réseau.

Même configuration que Tests/test_scores_standings_contract.py : variables
d'environnement avant l'import de main, SQLite temporaire dans tmp_path,
TestClient dans un « with », réinitialisation de la limitation des tentatives.

Aucun appel réseau réel : le fournisseur football-data.org est soit le vrai
FootballDataProvider branché sur httpx.MockTransport (endpoint), soit construit
directement avec un transport simulé (tests async du provider). La clé API est
factice ("test-key"), max_retries=0 et min_interval=0.0.
"""

from __future__ import annotations

import copy
import os
import sys
from datetime import datetime, timedelta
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
from provider.football_data import FootballDataProvider  # noqa: E402

BASE_URL = "https://api.football-data.org/v4"
TEST_API_KEY = "test-key"  # clé factice, jamais une vraie clé API

# Ensemble exact des clés de _normalize_provider_match (identique à /api/scores).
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

_MISSING = object()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_head2head_contract_test.db"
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


def _assert_iso_utc(value):
    assert isinstance(value, str) and value, value
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None, value
    assert parsed.utcoffset() == timedelta(0), value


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
        if route is None and "*" in self.routes:
            route = self.routes["*"]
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


def _make_provider(payload: Any):
    """Provider réel sur transport simulé pour les tests async directs.

    `payload` est le corps JSON servi pour toute requête ; les requêtes émises
    sont capturées afin de vérifier qu'aucun appel n'a lieu quand il ne faut pas.
    """
    backend = _MockBackend({"*": payload})
    transport = httpx.MockTransport(backend)
    provider = FootballDataProvider(
        client=httpx.AsyncClient(transport=transport),
        base_url=BASE_URL,
        api_key=TEST_API_KEY,
        min_interval=0.0,
        max_retries=0,
    )
    return provider, backend.requests


def _raw_h2h_match(
    fixture_id=1001,
    *,
    utc_date="2026-12-18T20:00:00Z",
    status="FINISHED",
    competition: Any = _MISSING,
    score: Any = _MISSING,
    venue: Any = "Emirates Stadium",
) -> dict[str, Any]:
    """Match brut tel que renvoyé par /v4/matches/{id}/head2head."""
    match: dict[str, Any] = {
        "id": fixture_id,
        "utcDate": utc_date,
        "status": status,
        "matchday": 17,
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
    }
    if competition is _MISSING:
        match["competition"] = {
            "id": 2021,
            "code": "PL",
            "name": "Premier League",
            "emblem": "https://example.test/competition.png",
            "country": "England",
        }
    elif competition is not None:
        match["competition"] = competition

    if score is _MISSING:
        match["score"] = {"fullTime": {"home": 2, "away": 1}}
    elif score is not None:
        match["score"] = score

    if venue is not _MISSING:
        match["venue"] = venue
    return match


# ---------------------------------------------------------------------------
# A. FootballDataProvider.get_head2head : tests async directs, sans réseau
# ---------------------------------------------------------------------------


INVALID_MATCH_IDS = [
    pytest.param(0, id="zero"),
    pytest.param(-1, id="negatif"),
    pytest.param(None, id="none"),
    pytest.param(True, id="booleen-vrai"),
    pytest.param(False, id="booleen-faux"),
    pytest.param("", id="chaine-vide"),
    pytest.param("   ", id="espaces-uniquement"),
    pytest.param("abc", id="chaine-non-numerique"),
    pytest.param("0", id="chaine-zero"),
    pytest.param("-5", id="chaine-negative"),
]


@pytest.mark.parametrize("bad_match_id", INVALID_MATCH_IDS)
async def test_get_head2head_identifiant_invalide_retourne_vide_sans_requete(
    bad_match_id,
):
    provider, captured = _make_provider(
        {"matches": [_raw_h2h_match(9999)]}
    )

    matches = await provider.get_head2head(bad_match_id)

    assert matches == []
    assert captured == []


@pytest.mark.parametrize(
    ("limit", "expected_limit"),
    [
        pytest.param(0, "1", id="zero-borne-a-1"),
        pytest.param(-5, "1", id="negatif-borne-a-1"),
        pytest.param(1, "1", id="minimum-1"),
        pytest.param(10, "10", id="valeur-intermediaire-10"),
        pytest.param(50, "50", id="maximum-50"),
        pytest.param(51, "50", id="au-dessus-du-maximum-51"),
        pytest.param(1000, "50", id="tres-grand-1000"),
        pytest.param(None, "50", id="none-non-convertible"),
        pytest.param("abc", "50", id="chaine-non-convertible"),
        pytest.param(10.9, "10", id="flottant-tronque-par-int"),
    ],
)
async def test_get_head2head_borne_la_limite_entre_1_et_50(limit, expected_limit):
    provider, captured = _make_provider({"matches": []})

    await provider.get_head2head(123, limit=limit)

    assert len(captured) == 1
    request = captured[0]
    assert request.method == "GET"
    assert request.url.path == "/v4/matches/123/head2head"
    assert request.url.params.get("limit") == expected_limit
    assert request.headers.get("X-Auth-Token") == TEST_API_KEY


async def test_get_head2head_limite_par_defaut_vaut_50():
    provider, captured = _make_provider({"matches": []})

    await provider.get_head2head(321)

    assert len(captured) == 1
    assert captured[0].url.path == "/v4/matches/321/head2head"
    assert captured[0].url.params.get("limit") == "50"


@pytest.mark.parametrize(
    ("match_id", "expected_path_id"),
    [
        pytest.param(123, "123", id="entier"),
        pytest.param("456", "456", id="chaine-numerique"),
        pytest.param(" 789 ", "789", id="chaine-numerique-espaces"),
    ],
)
async def test_get_head2head_identifiant_positif_construit_le_chemin(
    match_id, expected_path_id
):
    provider, captured = _make_provider({"matches": []})

    await provider.get_head2head(match_id)

    assert len(captured) == 1
    assert captured[0].url.path == f"/v4/matches/{expected_path_id}/head2head"


async def test_get_head2head_trie_du_plus_recent_au_plus_ancien():
    payload = {
        "matches": [
            _raw_h2h_match(1, utc_date="2025-01-01T10:00:00Z"),
            _raw_h2h_match(4, utc_date="2026-12-01T20:00:00Z"),
            _raw_h2h_match(3, utc_date="2024-03-03T18:00:00Z"),
            _raw_h2h_match(2, utc_date="2026-05-01T15:00:00Z"),
        ]
    }
    provider, captured = _make_provider(payload)

    matches = await provider.get_head2head(123)

    assert len(captured) == 1
    assert [match.provider_id for match in matches] == ["4", "2", "1", "3"]
    assert [match.utc_date for match in matches] == [
        "2026-12-01T20:00:00Z",
        "2026-05-01T15:00:00Z",
        "2025-01-01T10:00:00Z",
        "2024-03-03T18:00:00Z",
    ]


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({}, id="matches-absent"),
        pytest.param({"matches": None}, id="matches-null"),
        pytest.param({"matches": "pas-une-liste"}, id="matches-chaine"),
        pytest.param({"matches": {"id": 1}}, id="matches-objet"),
        pytest.param({"matches": 42}, id="matches-entier"),
        pytest.param({"matches": []}, id="matches-liste-vide"),
    ],
)
async def test_get_head2head_matches_absent_null_non_liste_ou_vide_retourne_vide(
    payload,
):
    provider, captured = _make_provider(payload)

    matches = await provider.get_head2head(123)

    assert matches == []
    # La requête fournisseur a bien été émise : la réponse vide est valide.
    assert len(captured) == 1


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "fullTime": {"home": 5, "away": 4},
                "penalties": {"home": 4, "away": 3},
            },
            {
                "home_score": 1,
                "away_score": 1,
                "home_penalties": 4,
                "away_penalties": 3,
            },
            id="fulltime-moins-penalties",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "regularTime": {"home": 2, "away": 1},
                "extraTime": {"home": 1, "away": 0},
                "penalties": {"home": 4, "away": 3},
            },
            {
                "home_score": 3,
                "away_score": 1,
                "home_penalties": 4,
                "away_penalties": 3,
            },
            id="regular-time-plus-extra-time-plus-penalties",
        ),
        pytest.param(
            {
                "duration": "PENALTY_SHOOTOUT",
                "regularTime": {"home": 1, "away": 1},
                "penalties": {"home": 5, "away": 4},
            },
            {
                "home_score": 1,
                "away_score": 1,
                "home_penalties": 5,
                "away_penalties": 4,
            },
            id="regular-time-sans-extra-time",
        ),
        pytest.param(
            {"duration": "REGULAR", "fullTime": {"home": 2, "away": 1}},
            {
                "home_score": 2,
                "away_score": 1,
                "home_penalties": None,
                "away_penalties": None,
            },
            id="match-normal-duration-regular",
        ),
        pytest.param(
            {"fullTime": {"home": 0, "away": 0}},
            {
                "home_score": 0,
                "away_score": 0,
                "home_penalties": None,
                "away_penalties": None,
            },
            id="match-normal-sans-duration",
        ),
    ],
)
async def test_get_head2head_separe_les_tirs_au_but(score, expected):
    provider, _ = _make_provider(
        {"matches": [_raw_h2h_match(555, score=score)]}
    )

    matches = await provider.get_head2head(123)

    assert len(matches) == 1
    match = matches[0]
    assert match.home_score == expected["home_score"]
    assert match.away_score == expected["away_score"]
    assert match.home_penalties == expected["home_penalties"]
    assert match.away_penalties == expected["away_penalties"]


@pytest.mark.parametrize(
    ("competition", "expected_code"),
    [
        pytest.param(
            {"id": 9999, "code": "FAC", "name": "FA Cup"},
            "FAC",
            id="hors-sept-code-fac",
        ),
        pytest.param(
            {"id": 9999, "code": "CH", "name": "Championship"},
            "CH",
            id="hors-sept-code-ch",
        ),
        pytest.param(
            {"id": 9999, "name": "Compétition sans code"},
            "9999",
            id="id-inconnu-sans-code",
        ),
        pytest.param(
            {"id": 9999, "code": "", "name": "Code vide"},
            "9999",
            id="id-inconnu-code-vide",
        ),
        pytest.param(
            {"id": 9999, "code": "   ", "name": "Code espaces"},
            "9999",
            id="id-inconnu-code-espaces",
        ),
        pytest.param(
            {"id": "abc", "name": "Id non entier"},
            "UNKNOWN",
            id="id-non-entier-sans-code",
        ),
        pytest.param(
            {"code": "   "},
            "UNKNOWN",
            id="ni-code-valide-ni-id-entier",
        ),
        pytest.param({}, "UNKNOWN", id="competition-vide"),
        pytest.param(None, "UNKNOWN", id="competition-absente"),
        pytest.param(
            {"id": 2021, "code": "PL", "name": "Premier League"},
            "PL",
            id="competition-des-sept-connue",
        ),
    ],
)
async def test_get_head2head_conserve_competition_hors_sept_et_repli_code(
    competition, expected_code
):
    provider, _ = _make_provider(
        {"matches": [_raw_h2h_match(777, competition=competition)]}
    )

    matches = await provider.get_head2head(123)

    assert len(matches) == 1
    assert matches[0].competition_code == expected_code


# ---------------------------------------------------------------------------
# B. GET /api/fixtures/{fixture_id}/h2h : contrat public via TestClient
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lang", "expected_label"),
    [
        pytest.param("fr", "Terminé", id="fr"),
        pytest.param("en", "Finished", id="en"),
        pytest.param("ar", "انتهت", id="ar"),
    ],
)
def test_h2h_ligne_meme_forme_que_scores_et_libelle_localise(
    client, lang, expected_label
):
    raw_match = _raw_h2h_match(
        fixture_id=1001,
        status="FINISHED",
        utc_date="2026-12-18T20:00:00Z",
        score={"fullTime": {"home": 2, "away": 1}},
    )
    backend = _install_provider(
        client,
        {"/matches/1001/head2head": {"matches": [raw_match]}},
    )

    response = client.get(
        "/api/fixtures/1001/h2h",
        params={"lang": lang},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    row = body[0]
    assert set(row.keys()) == EXPECTED_MATCH_KEYS
    assert row["id"] == 1001
    assert row["date"] == "2026-12-18T20:00:00Z"
    assert row["status"] == "FINISHED"
    assert row["status_label"] == expected_label
    assert row["home_team"] == "Arsenal"
    assert row["away_team"] == "Chelsea"
    assert row["competition_code"] == "PL"
    assert row["league_id"] == 2021
    assert row["home_score"] == 2
    assert row["away_score"] == 1
    assert row["home_penalties"] is None
    assert row["away_penalties"] is None

    assert len(backend.requests) == 1
    request = backend.requests[0]
    assert request.method == "GET"
    assert request.url.path == "/v4/matches/1001/head2head"
    assert request.url.params.get("limit") == "50"
    assert request.headers.get("X-Auth-Token") == TEST_API_KEY


def test_h2h_endpoint_separe_les_tirs_au_but(client):
    shootout = _raw_h2h_match(
        fixture_id=2001,
        utc_date="2026-11-01T20:00:00Z",
        status="FINISHED",
        score={
            "duration": "PENALTY_SHOOTOUT",
            "fullTime": {"home": 5, "away": 4},
            "penalties": {"home": 4, "away": 3},
        },
    )
    normal = _raw_h2h_match(
        fixture_id=2002,
        utc_date="2026-10-01T20:00:00Z",
        status="FINISHED",
        score={"duration": "REGULAR", "fullTime": {"home": 2, "away": 1}},
    )
    backend = _install_provider(
        client,
        {"/matches/1001/head2head": {"matches": [normal, shootout]}},
    )

    response = client.get("/api/fixtures/1001/h2h")

    assert response.status_code == 200, response.text
    assert len(backend.requests) == 1
    rows = response.json()
    assert len(rows) == 2
    # Le provider trie du plus récent au plus ancien.
    by_id = {row["id"]: row for row in rows}
    assert rows[0]["id"] == 2001
    assert rows[1]["id"] == 2002

    penalty_row = by_id[2001]
    assert set(penalty_row.keys()) == EXPECTED_MATCH_KEYS
    assert penalty_row["home_score"] == 1
    assert penalty_row["away_score"] == 1
    assert penalty_row["home_penalties"] == 4
    assert penalty_row["away_penalties"] == 3

    normal_row = by_id[2002]
    assert normal_row["home_score"] == 2
    assert normal_row["away_score"] == 1
    assert normal_row["home_penalties"] is None
    assert normal_row["away_penalties"] is None


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"matches": []}, id="liste-vide"),
        pytest.param({}, id="matches-absent"),
        pytest.param({"matches": None}, id="matches-null"),
    ],
)
def test_h2h_reponse_vide_retourne_200_liste_vide_avec_en_tetes_cache(
    client, payload
):
    backend = _install_provider(
        client,
        {"/matches/1001/head2head": payload},
    )

    response = client.get("/api/fixtures/1001/h2h")

    assert response.status_code == 200, response.text
    assert response.json() == []
    assert len(backend.requests) == 1
    assert response.headers["X-Pitchside-Cache"] == "fresh-or-hit"
    _assert_iso_utc(response.headers["X-Pitchside-Updated-At"])
    poll_after = response.headers["X-Pitchside-Poll-After"]
    assert poll_after.isdigit() and int(poll_after) >= 15


@pytest.mark.parametrize(
    "bad_fixture_id",
    [
        pytest.param("0", id="zero"),
        pytest.param("-1", id="negatif"),
        pytest.param("abc", id="non-numerique"),
    ],
)
def test_h2h_fixture_id_invalide_retourne_422_sans_appel_fournisseur(
    client, bad_fixture_id
):
    backend = _install_provider(client, {})

    response = client.get(f"/api/fixtures/{bad_fixture_id}/h2h")

    assert response.status_code == 422, response.text
    assert backend.requests == []


@pytest.mark.parametrize(
    ("provider_status", "expected_status", "expected_detail"),
    [
        pytest.param(404, 404, "Ressource introuvable.", id="http-404"),
        pytest.param(
            429,
            503,
            "Limite temporaire du fournisseur atteinte.",
            id="quota-429",
        ),
        pytest.param(500, 502, "Erreur du fournisseur football.", id="http-500"),
        pytest.param(403, 502, "Erreur du fournisseur football.", id="http-403"),
    ],
)
def test_h2h_erreur_fournisseur_sans_cache_retourne_erreur_francaise_exacte(
    client, provider_status, expected_status, expected_detail
):
    def failure(request):
        return httpx.Response(provider_status, json={"message": "upstream"})

    backend = _install_provider(
        client,
        {"/matches/1001/head2head": failure},
        max_retries=0,
    )

    response = client.get("/api/fixtures/1001/h2h")

    # max_retries=0 : un seul appel fournisseur, aucun nouvel essai.
    assert len(backend.requests) == 1
    assert response.status_code == expected_status, response.text
    assert response.json() == {"detail": expected_detail}


def test_h2h_cache_partage_entre_les_langues_un_seul_appel_fournisseur(client):
    raw_match = _raw_h2h_match(
        fixture_id=1001,
        status="FINISHED",
        utc_date="2026-12-18T20:00:00Z",
        score={"fullTime": {"home": 2, "away": 1}},
    )
    backend = _install_provider(
        client,
        {"/matches/1001/head2head": {"matches": [raw_match]}},
    )

    fr = client.get("/api/fixtures/1001/h2h", params={"lang": "fr"})
    en = client.get("/api/fixtures/1001/h2h", params={"lang": "en"})
    ar = client.get("/api/fixtures/1001/h2h", params={"lang": "ar"})

    for response in (fr, en, ar):
        assert response.status_code == 200, response.text
        assert response.headers["X-Pitchside-Cache"] == "fresh-or-hit"
        _assert_iso_utc(response.headers["X-Pitchside-Updated-At"])
    assert (
        fr.headers["X-Pitchside-Updated-At"]
        == en.headers["X-Pitchside-Updated-At"]
        == ar.headers["X-Pitchside-Updated-At"]
    )

    # La langue ne change pas la clé de cache : un seul appel fournisseur.
    assert len(backend.requests) == 1
    assert backend.requests[0].url.path == "/v4/matches/1001/head2head"

    fr_row = fr.json()[0]
    en_row = en.json()[0]
    ar_row = ar.json()[0]
    assert fr_row["status_label"] == "Terminé"
    assert en_row["status_label"] == "Finished"
    assert ar_row["status_label"] == "انتهت"
    assert set(fr_row.keys()) == EXPECTED_MATCH_KEYS
    assert set(en_row.keys()) == EXPECTED_MATCH_KEYS
    # Les deux réponses ne diffèrent que par le libellé localisé du statut.
    assert {
        key: value for key, value in fr_row.items() if key != "status_label"
    } == {
        key: value for key, value in en_row.items() if key != "status_label"
    }

    entry = client.portal.call(
        client.app.state.cache.get, "fixture:1001:h2h"
    )
    assert entry is not None
