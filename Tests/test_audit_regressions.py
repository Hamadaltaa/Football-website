"""Tests de non-régression des corrections de l'audit Pitchside (sans réseau).

Réutilise exactement la méthode de configuration de Tests/test_auth.py :
variables d'environnement avant l'import de main, SQLite temporaire dans
tmp_path, TestClient dans un « with », réinitialisation de la limitation
des tentatives. Le fournisseur football-data.org est simulé par de vrais
objets de production (FootballDataProvider pour /api/scores et /api/standings,
FootballDataClient pour /api/fixtures/{id}) branchés sur httpx.MockTransport :
aucun appel réseau réel.
"""

from __future__ import annotations

import copy
import os
import sys
from datetime import date, datetime, timedelta, timezone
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
import competitions as competitions_catalog  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402
from provider.football_data import FootballDataProvider  # noqa: E402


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


BASE_URL = "https://api.football-data.org/v4"
TEST_API_KEY = "test-key"  # clé factice, jamais une vraie clé API

# Ordre de enabled_competitions() : PL, CL, FL1, BL1, SA, DED, PD.
ALL_COMPETITIONS_IDS = "2021,2001,2015,2002,2019,2003,2014"
SCORES_PARAMS = {
    "dateFrom": "2026-12-18",
    # dateTo est exclusif côté football-data.org : 19 inclus => 2026-12-20.
    "dateTo": "2026-12-20",
    "competitions": ALL_COMPETITIONS_IDS,
}


class _MockTransportRecorder:
    """Transport httpx simulé : aucune requête réseau, appels enregistrés."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/v4/"):
            path = path[len("/v4"):]
        params = {}
        for key, value in request.url.params.multi_items():
            params[key] = int(value) if value.isdigit() else value
        self.calls.append((path, params))
        if path not in self.responses:
            return httpx.Response(404, json={"detail": "not found"})
        return httpx.Response(
            200, json=copy.deepcopy(self.responses[path])
        )


def _install_provider(client, responses):
    """Branche le provider et le client réels sur un MockTransport partagé."""
    recorder = _MockTransportRecorder(responses)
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


def _assert_iso_utc(value):
    assert isinstance(value, str) and value, value
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None, value
    assert parsed.utcoffset() == timedelta(0), value


# Contrat logos actuel (football-data.org v4) : ces clés sont légitimes dans
# les réponses normalisées, uniquement sous forme d'URL https ou null.
ALLOWED_LOGO_KEYS = frozenset(
    {
        "home_logo",
        "away_logo",
        "team_logo",
        "competition_logo",
    }
)

# Champs logo attendus sur chaque match normalisé (/api/scores et /api/fixtures).
MATCH_LOGO_KEYS = frozenset({"home_logo", "away_logo", "competition_logo"})

# Clés qui ne doivent jamais fuiter dans une réponse normalisée : champs bruts
# du fournisseur (crest, emblem…), badges/drapeaux et toute photo de joueur.
LOGO_KEYS = frozenset(
    {
        "crest",
        "crest_url",
        "logo",
        "badge",
        "emblem",
        "flag",
        "player_photo",
        "player_photo_url",
        "player_image",
        "photo",
        "photo_url",
        "portrait",
        "headshot",
        "image",
        "image_url",
    }
)
assert ALLOWED_LOGO_KEYS.isdisjoint(LOGO_KEYS)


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


def _iter_dicts(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _iter_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_dicts(child)


def _all_values(value, out=None):
    out = [] if out is None else out
    if isinstance(value, dict):
        for child in value.values():
            _all_values(child, out)
    elif isinstance(value, list):
        for child in value:
            _all_values(child, out)
    else:
        out.append(value)
    return out


def _assert_only_https_or_null_logos(body):
    """Chaque champ logo présent vaut null ou une URL https absolue avec hôte."""
    for item in _iter_dicts(body):
        for key in ALLOWED_LOGO_KEYS & set(item):
            logo = item[key]
            if logo is None:
                continue
            assert isinstance(logo, str), (key, logo)
            assert logo, (key, logo)
            assert logo.lower().startswith("https://"), (key, logo)
            assert not any(char.isspace() for char in logo), (key, logo)
            remainder = logo[len("https://"):]
            assert remainder and not remainder.startswith("/"), (key, logo)


def _assert_no_forbidden_media_keys(body):
    leaked = LOGO_KEYS & _all_keys(body)
    assert not leaked, f"Clés média/logo brutes exposées : {sorted(leaked)}"


def _assert_no_player_photo(body, photo_url):
    keys = _all_keys(body)
    assert not any("photo" in key or "player" in key for key in keys), sorted(keys)
    values = _all_values(body)
    assert photo_url not in values
    for value in values:
        if isinstance(value, str):
            lowered = value.lower()
            assert "photo" not in lowered, value
            assert "/players/" not in lowered, value


_MISSING = object()


def _match_payload(
    fixture_id: int = 12345,
    *,
    home_crest: Any = "https://example.test/arsenal.png",
    away_crest: Any = "https://example.test/chelsea.png",
    emblem: Any = _MISSING,
) -> dict:
    """Payload /matches simulé. `_MISSING` retire la clé correspondante."""
    home_team: dict[str, Any] = {"id": 1, "name": "Arsenal"}
    if home_crest is not _MISSING:
        home_team["crest"] = home_crest
    away_team: dict[str, Any] = {"id": 2, "name": "Chelsea"}
    if away_crest is not _MISSING:
        away_team["crest"] = away_crest
    competition: dict[str, Any] = {"id": 2021, "code": "PL", "name": "Premier League"}
    if emblem is not _MISSING:
        competition["emblem"] = emblem
    return {
        "id": fixture_id,
        "utcDate": "2026-12-18T20:00:00Z",
        "status": "FINISHED",
        "matchday": 17,
        "venue": "Emirates Stadium",
        "homeTeam": home_team,
        "awayTeam": away_team,
        "competition": competition,
        "score": {"fullTime": {"home": 2, "away": 1}},
    }


def _standings_payload(
    *,
    competition: Any = _MISSING,
    team_crest: Any = "https://example.test/a.png",
) -> dict:
    """Payload standings simulé. `_MISSING` retire la clé correspondante."""
    team: dict[str, Any] = {"id": 1, "name": "Arsenal"}
    if team_crest is not _MISSING:
        team["crest"] = team_crest
    payload: dict[str, Any] = {
        "standings": [
            {
                "type": "TOTAL",
                "stage": "REGULAR_SEASON",
                "table": [
                    {
                        "position": 1,
                        "team": team,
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
    if competition is not _MISSING:
        payload["competition"] = competition
    return payload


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
# 2. Logos exposés uniquement en HTTPS (contrat v4), aucune photo de joueur
#
# Règle actuelle : home_logo / away_logo / team_logo / competition_logo sont
# légitimes, mais seulement sous forme d'URL https absolue (hôte non vide)
# conservée telle quelle, ou null. http://, javascript:, data:, chemin relatif,
# valeur non textuelle, vide ou champ absent => null, sans erreur.
# Aucune photo de joueur et aucune clé brute du fournisseur (crest, emblem…).
# ---------------------------------------------------------------------------


def test_scores_response_exposes_https_logos(client):
    provider = _install_provider(client, {"/matches": {"matches": [_match_payload()]}})

    response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19"},
    )

    assert response.status_code == 200, response.text
    assert provider.calls == [
        ("/matches", SCORES_PARAMS)
    ]
    body = response.json()
    assert isinstance(body, list) and body
    match = body[0]

    assert match["home_logo"] == "https://example.test/arsenal.png"
    assert match["away_logo"] == "https://example.test/chelsea.png"
    # La payload simulée n'expose pas competition.emblem : le champ existe et
    # vaut null (aucune erreur, aucun appel réseau supplémentaire).
    assert "competition_logo" in match
    assert match["competition_logo"] is None

    # Champs existants inchangés.
    assert match["competition"] == "Premier League"
    assert match["competition_code"] == "PL"
    assert match["home_team"] == "Arsenal"
    assert match["away_team"] == "Chelsea"
    assert match["home_team_id"] == 1
    assert match["away_team_id"] == 2

    _assert_only_https_or_null_logos(body)
    _assert_no_forbidden_media_keys(body)


def test_fixture_detail_response_exposes_https_logos(client):
    payload = _match_payload(
        fixture_id=12345,
        emblem="https://example.test/pl-emblem.png",
    )
    provider = _install_provider(client, {"/matches/12345": payload})

    response = client.get("/api/fixtures/12345")

    assert response.status_code == 200, response.text
    assert provider.calls == [("/matches/12345", {})]
    body = response.json()
    assert body["id"] == 12345
    assert body["home_logo"] == "https://example.test/arsenal.png"
    assert body["away_logo"] == "https://example.test/chelsea.png"
    assert body["competition_logo"] == "https://example.test/pl-emblem.png"
    assert body["competition_code"] == "PL"
    assert body["home_team"] == "Arsenal"
    assert body["away_team"] == "Chelsea"
    _assert_only_https_or_null_logos(body)
    _assert_no_forbidden_media_keys(body)


def test_standings_response_exposes_https_logos(client):
    provider = _install_provider(
        client,
        {
            "/competitions/2021/standings": _standings_payload(
                competition={
                    "id": 2021,
                    "code": "PL",
                    "name": "Premier League",
                    "emblem": "https://example.test/pl-emblem.png",
                }
            )
        },
    )

    response = client.get("/api/standings/PL", params={"season": 2026})

    assert response.status_code == 200, response.text
    assert provider.calls == [("/competitions/2021/standings", {"season": 2026})]
    body = response.json()
    assert body["season"] == 2026
    assert body["competition_logo"] == "https://example.test/pl-emblem.png"
    assert body["standings"]
    assert body["stale"] is False
    _assert_iso_utc(body["updated_at"])
    row = body["standings"][0]
    assert row["team"] == "Arsenal"
    assert row["team_id"] == 1
    assert row["team_logo"] == "https://example.test/a.png"
    _assert_only_https_or_null_logos(body)
    _assert_no_forbidden_media_keys(body)


# --- /api/scores : valeurs de crest/emblem ---------------------------------


def test_scores_exposes_emblem_and_crests_as_is_when_https(client):
    emblem = "https://example.test/pl-emblem.png"
    payload = _match_payload(
        home_crest="https://example.test/arsenal.png?size=small&v=2",
        away_crest="HTTPS://CDN.Example.TEST/Chelsea/crest.PNG?v=2",
        emblem=emblem,
    )
    provider = _install_provider(client, {"/matches": {"matches": [payload]}})

    response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19"},
    )

    assert response.status_code == 200, response.text
    assert provider.calls == [
        ("/matches", SCORES_PARAMS)
    ]
    match = response.json()[0]
    # Adresse conservée telle quelle (query string et casse du schéma incluses).
    assert match["home_logo"] == "https://example.test/arsenal.png?size=small&v=2"
    assert match["away_logo"] == "HTTPS://CDN.Example.TEST/Chelsea/crest.PNG?v=2"
    assert match["competition_logo"] == emblem


BAD_LOGO_VALUES = [
    pytest.param("http://example.test/arsenal.png", id="http-scheme"),
    pytest.param("javascript:alert(1)", id="javascript-scheme"),
    pytest.param("data:image/png;base64,AAAA", id="data-uri"),
    pytest.param("/images/arsenal.png", id="absolute-path"),
    pytest.param("//example.test/arsenal.png", id="protocol-relative"),
    pytest.param("arsenal.png", id="bare-filename"),
    pytest.param("", id="empty-string"),
    pytest.param("   ", id="blank-string"),
    pytest.param("https://", id="https-without-host"),
    pytest.param("https:///arsenal.png", id="https-without-netloc"),
    pytest.param("ftp://example.test/arsenal.png", id="ftp-scheme"),
    pytest.param(123, id="integer"),
    pytest.param(True, id="boolean"),
    pytest.param(["https://example.test/arsenal.png"], id="list"),
    pytest.param({"url": "https://example.test/arsenal.png"}, id="object"),
    pytest.param(None, id="null"),
]


@pytest.mark.parametrize("bad_value", BAD_LOGO_VALUES)
def test_scores_logo_fields_are_null_for_invalid_values(client, bad_value):
    payload = _match_payload(
        home_crest=bad_value,
        away_crest=_MISSING,
        emblem=bad_value,
    )
    provider = _install_provider(client, {"/matches": {"matches": [payload]}})

    response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19"},
    )

    assert response.status_code == 200, response.text
    assert provider.calls == [
        ("/matches", SCORES_PARAMS)
    ]
    match = response.json()[0]
    assert MATCH_LOGO_KEYS <= set(match)
    assert match["home_logo"] is None
    assert match["away_logo"] is None
    assert match["competition_logo"] is None
    # La validation des logos ne touche pas les autres champs.
    assert match["home_team"] == "Arsenal"
    assert match["away_team"] == "Chelsea"
    assert match["competition_code"] == "PL"


def test_scores_logo_fields_are_null_when_provider_omits_them(client):
    payload = _match_payload(home_crest=_MISSING, away_crest=_MISSING)
    assert "crest" not in payload["homeTeam"]
    assert "crest" not in payload["awayTeam"]
    assert "emblem" not in payload["competition"]
    provider = _install_provider(client, {"/matches": {"matches": [payload]}})

    response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19"},
    )

    assert response.status_code == 200, response.text
    assert provider.calls == [
        ("/matches", SCORES_PARAMS)
    ]
    match = response.json()[0]
    assert MATCH_LOGO_KEYS <= set(match)
    assert match["home_logo"] is None
    assert match["away_logo"] is None
    assert match["competition_logo"] is None


# --- /api/standings/PL : team_logo + competition_logo ---------------------


def test_standings_exposes_https_team_logo_and_competition_logo(client):
    provider = _install_provider(
        client,
        {
            "/competitions/2021/standings": _standings_payload(
                competition={
                    "id": 2021,
                    "code": "PL",
                    "name": "Premier League",
                    "emblem": "https://example.test/pl-emblem.png",
                },
                team_crest="https://example.test/arsenal-crest.png",
            )
        },
    )

    response = client.get("/api/standings/PL", params={"season": 2026})

    assert response.status_code == 200, response.text
    assert provider.calls == [("/competitions/2021/standings", {"season": 2026})]
    body = response.json()
    assert body["competition_logo"] == "https://example.test/pl-emblem.png"
    assert body["stale"] is False
    _assert_iso_utc(body["updated_at"])
    row = body["standings"][0]
    assert row["team_logo"] == "https://example.test/arsenal-crest.png"
    # Champs existants inchangés.
    assert row["team"] == "Arsenal"
    assert row["team_id"] == 1
    assert row["position"] == 1
    assert row["points"] == 39
    _assert_only_https_or_null_logos(body)
    _assert_no_forbidden_media_keys(body)


@pytest.mark.parametrize(
    ("competition", "expected_competition_logo"),
    [
        pytest.param(_MISSING, None, id="no-competition-block"),
        pytest.param(
            {"id": 2021, "name": "Premier League"},
            None,
            id="competition-without-emblem",
        ),
        pytest.param(
            {"id": 2021, "name": "Premier League", "emblem": None},
            None,
            id="emblem-null",
        ),
        pytest.param(
            {"id": 2021, "name": "Premier League", "emblem": "http://example.test/pl.png"},
            None,
            id="emblem-http",
        ),
        pytest.param(
            {"id": 2021, "name": "Premier League", "emblem": "javascript:alert(1)"},
            None,
            id="emblem-javascript",
        ),
        pytest.param(
            {"id": 2021, "name": "Premier League", "emblem": "data:image/png;base64,AAAA"},
            None,
            id="emblem-data-uri",
        ),
        pytest.param(
            {"id": 2021, "name": "Premier League", "emblem": 42},
            None,
            id="emblem-non-string",
        ),
        pytest.param("not-an-object", None, id="competition-not-an-object"),
        pytest.param(
            {"id": 2021, "name": "Premier League", "emblem": "https://example.test/pl.png"},
            "https://example.test/pl.png",
            id="emblem-https",
        ),
    ],
)
def test_standings_competition_logo_is_https_or_null(
    client, competition, expected_competition_logo
):
    provider = _install_provider(
        client,
        {"/competitions/2021/standings": _standings_payload(competition=competition)},
    )

    response = client.get("/api/standings/PL", params={"season": 2026})

    assert response.status_code == 200, response.text
    assert provider.calls == [("/competitions/2021/standings", {"season": 2026})]
    body = response.json()
    assert body["season"] == 2026
    assert body["competition_logo"] == expected_competition_logo
    assert body["standings"]
    # Le logo d'équipe reste indépendant du logo de compétition.
    assert body["standings"][0]["team_logo"] == "https://example.test/a.png"


@pytest.mark.parametrize(
    ("team_crest", "expected_team_logo"),
    [
        pytest.param(_MISSING, None, id="crest-absent"),
        pytest.param(None, None, id="crest-null"),
        pytest.param("", None, id="crest-empty"),
        pytest.param("http://example.test/a.png", None, id="crest-http"),
        pytest.param("javascript:alert(1)", None, id="crest-javascript"),
        pytest.param("data:image/png;base64,AAAA", None, id="crest-data-uri"),
        pytest.param("/images/a.png", None, id="crest-relative"),
        pytest.param(123, None, id="crest-integer"),
        pytest.param(
            "https://example.test/a.png", "https://example.test/a.png", id="crest-https"
        ),
    ],
)
def test_standings_team_logo_is_https_or_null(client, team_crest, expected_team_logo):
    provider = _install_provider(
        client,
        {"/competitions/2021/standings": _standings_payload(team_crest=team_crest)},
    )

    response = client.get("/api/standings/PL", params={"season": 2026})

    assert response.status_code == 200, response.text
    assert provider.calls == [("/competitions/2021/standings", {"season": 2026})]
    row = response.json()["standings"][0]
    assert row["team_logo"] == expected_team_logo
    assert row["team"] == "Arsenal"
    assert row["team_id"] == 1


@pytest.mark.parametrize(
    ("standings_value", "emblem", "expected_competition_logo"),
    [
        pytest.param(
            [
                {
                    "type": "HOME",
                    "stage": "REGULAR_SEASON",
                    "table": [
                        {
                            "position": 1,
                            "team": {
                                "id": 1,
                                "name": "Arsenal",
                                "crest": "https://example.test/a.png",
                            },
                            "points": 21,
                        }
                    ],
                }
            ],
            "https://example.test/pl-emblem.png",
            "https://example.test/pl-emblem.png",
            id="total-table-absent",
        ),
        pytest.param(
            [],
            "https://example.test/pl-emblem.png",
            "https://example.test/pl-emblem.png",
            id="empty-standings",
        ),
        pytest.param(
            _MISSING,
            "https://example.test/pl-emblem.png",
            "https://example.test/pl-emblem.png",
            id="standings-key-absent",
        ),
        pytest.param(_MISSING, "http://example.test/pl-emblem.png", None, id="emblem-http"),
        pytest.param(_MISSING, _MISSING, None, id="emblem-absent"),
    ],
)
def test_standings_early_return_without_total_table_keeps_competition_logo(
    client, standings_value, emblem, expected_competition_logo
):
    competition: dict[str, Any] = {"id": 2021, "code": "PL", "name": "Premier League"}
    if emblem is not _MISSING:
        competition["emblem"] = emblem
    payload: dict[str, Any] = {"competition": competition}
    if standings_value is not _MISSING:
        payload["standings"] = standings_value
    provider = _install_provider(
        client, {"/competitions/2021/standings": payload}
    )

    response = client.get("/api/standings/PL", params={"season": 2026})

    assert response.status_code == 200, response.text
    assert provider.calls == [("/competitions/2021/standings", {"season": 2026})]
    # Retour anticipé : aucun tableau TOTAL, mais competition_logo est conservé.
    body = response.json()
    updated_at = body.pop("updated_at")
    stale = body.pop("stale")
    assert stale is False
    _assert_iso_utc(updated_at)
    assert body == {
        "season": 2026,
        "competition_logo": expected_competition_logo,
        "standings": [],
    }


# --- /api/fixtures/{id} : mêmes règles ------------------------------------


@pytest.mark.parametrize("bad_value", BAD_LOGO_VALUES)
def test_fixture_detail_logo_fields_are_null_for_invalid_values(client, bad_value):
    payload = _match_payload(
        fixture_id=12345,
        home_crest=bad_value,
        away_crest=bad_value,
        emblem=bad_value,
    )
    provider = _install_provider(client, {"/matches/12345": payload})

    response = client.get("/api/fixtures/12345")

    assert response.status_code == 200, response.text
    assert provider.calls == [("/matches/12345", {})]
    body = response.json()
    assert body["id"] == 12345
    assert body["home_logo"] is None
    assert body["away_logo"] is None
    assert body["competition_logo"] is None
    assert body["competition_code"] == "PL"


# --- Aucune photo de joueur, champs existants préservés -------------------


def test_responses_never_expose_player_photos_or_raw_provider_media_keys(client):
    photo_url = "https://example.test/players/arsenal-9.png"
    fixture_id = 54321

    match_payload = _match_payload(emblem="https://example.test/pl-emblem.png")
    for team_key in ("homeTeam", "awayTeam"):
        # Champs de photo présents côté fournisseur : ils ne doivent pas fuiter.
        match_payload[team_key]["photo"] = photo_url
        match_payload[team_key]["playerPhoto"] = photo_url

    fixture_payload = copy.deepcopy(match_payload)
    fixture_payload["id"] = fixture_id

    standings_payload = _standings_payload(
        competition={
            "id": 2021,
            "code": "PL",
            "name": "Premier League",
            "emblem": "https://example.test/pl-emblem.png",
        }
    )
    standings_payload["standings"][0]["table"][0]["team"]["photo"] = photo_url

    provider = _install_provider(
        client,
        {
            "/matches": {"matches": [match_payload]},
            f"/matches/{fixture_id}": fixture_payload,
            "/competitions/2021/standings": standings_payload,
        },
    )

    scores_response = client.get(
        "/api/scores",
        params={"from": "2026-12-18", "to": "2026-12-19"},
    )
    fixture_response = client.get(f"/api/fixtures/{fixture_id}")
    standings_response = client.get("/api/standings/PL", params={"season": 2026})

    for response in (scores_response, fixture_response, standings_response):
        assert response.status_code == 200, response.text
        body = response.json()
        _assert_no_player_photo(body, photo_url)
        _assert_only_https_or_null_logos(body)
        _assert_no_forbidden_media_keys(body)

    # Un seul appel fournisseur par endpoint : aucun appel réseau supplémentaire.
    assert provider.calls == [
        ("/matches", SCORES_PARAMS),
        (f"/matches/{fixture_id}", {}),
        ("/competitions/2021/standings", {"season": 2026}),
    ]

    # Les logos attendus sont bien présents malgré les champs photo ignorés.
    assert scores_response.json()[0]["home_logo"] == "https://example.test/arsenal.png"
    assert fixture_response.json()["away_logo"] == "https://example.test/chelsea.png"
    assert (
        standings_response.json()["standings"][0]["team_logo"]
        == "https://example.test/a.png"
    )

    # Champs existants inchangés.
    assert scores_response.json()[0]["competition_code"] == "PL"
    assert fixture_response.json()["competition_code"] == "PL"
    assert fixture_response.json()["home_team_id"] == 1
    assert standings_response.json()["standings"][0]["team"] == "Arsenal"
    assert standings_response.json()["standings"][0]["team_id"] == 1


# ---------------------------------------------------------------------------
# 3. Classements sans season : current_season() + clé de cache saisonnière
# ---------------------------------------------------------------------------


class _FixedDateTime(datetime):
    """datetime figé pour tester la saison par défaut sans horloge réelle."""

    FIXED = datetime(2031, 8, 15, 12, 0, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return cls.FIXED.replace(tzinfo=None)
        return cls.FIXED.astimezone(tz)


def test_standings_without_season_uses_current_season_and_cache_key(
    client, monkeypatch
):
    # Date figée : août 2031 => season_for("PL", 2031-08-15) vaut 2031.
    expected_season = competitions_catalog.season_for("PL", date(2031, 8, 15))
    assert expected_season == 2031
    monkeypatch.setattr(main, "datetime", _FixedDateTime)
    provider = _install_provider(
        client,
        {"/competitions/2021/standings": _standings_payload()},
    )

    response = client.get("/api/standings/PL")

    assert response.status_code == 200, response.text
    assert provider.calls == [
        ("/competitions/2021/standings", {"season": expected_season})
    ]
    body = response.json()
    assert body["season"] == expected_season
    assert body["stale"] is False
    _assert_iso_utc(body["updated_at"])
    entry = client.portal.call(
        client.app.state.cache.get, f"standings:PL:{expected_season}"
    )
    assert entry is not None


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
    # Les deux requêtes appellent /matches avec les mêmes paramètres de
    # contrat (seul le filtrage live côté route et la clé de cache diffèrent).
    assert provider.calls == [
        ("/matches", SCORES_PARAMS),
        ("/matches", SCORES_PARAMS),
    ]
    # Le payload simulé est FINISHED : la vue live=true est filtrée à vide.
    assert live_response.json() == []
    assert regular_response.json()[0]["status"] == "FINISHED"
    live_entry = client.portal.call(
        client.app.state.cache.get, "matches:all:2026-12-18:2026-12-19:live"
    )
    regular_entry = client.portal.call(
        client.app.state.cache.get, "matches:all:2026-12-18:2026-12-19:all"
    )
    assert live_entry is not None
    assert regular_entry is not None
    assert live_entry.value == []
    assert len(regular_entry.value) == 1
    assert regular_entry.value[0]["status"] == "FINISHED"
    assert live_entry.value != regular_entry.value
