"""Tests DB-04b : chargement d'une saison par compétition (clubs + matchs).

Aucun appel réseau : httpx.MockTransport uniquement. Le fournisseur réel
``FootballDataProvider`` est branché sur un transport simulé afin de vérifier :

* les chemins et paramètres réellement envoyés par ``run_correspondance``
  (``/v4/competitions/{id}/teams?season=...`` et
  ``/v4/competitions/{id}/matches?season=...`` par compétition, saison
  courante pour les clubs, saison analysée pour les matchs, aucun
  ``dateFrom``/``dateTo``, aucun appel ``/matches`` global) ;
* ``get_competition_clubs`` sans saison (requête inchangée, aucun paramètre) ;
* ``get_season_matches`` (chemin, paramètre ``season`` seul, parsing, tri) ;
* 400/403 sur les matchs d'une compétition : avertissement stderr nommant la
  compétition en échec, poursuite des autres compétitions, CSV créé,
  correspondance par nom conservée pour la compétition en échec ;
* 429/500 persistants : ``CorrespondanceError``, aucun fichier créé.

Base SQLite temporaire créée par ``db.init_db()``, clubs fictifs uniquement.

Note base_url : la production utilise ``DEFAULT_BASE_URL`` avec le préfixe
``/v4`` ; la base de test reproduit exactement cette structure
(``https://api.test/v4``) pour que ``request.url.path`` soit le chemin complet
``/v4/competitions/...`` attendu par le contrat.
"""

from __future__ import annotations

import asyncio
import csv
import io
import os
import re
import sys
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_JWT_SECRET = "pitchside-test-secret-0123456789abcdefghijklmnopqrstuvwxyz"
PROD_ORIGIN = "https://hamadaltaa.github.io"

# Configuration obligatoire AVANT l'import de db (même méthode que les autres
# modules de Tests/).
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET"] = TEST_JWT_SECRET
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["CORS_ORIGINS"] = (
    f"{PROD_ORIGIN},http://localhost:5500,http://127.0.0.1:5500"
)
os.environ.pop("MIGRATION_DATABASE_URL", None)

import sqlalchemy as sa  # noqa: E402

import db  # noqa: E402
from importers import correspondance  # noqa: E402
from importers.correspondance import (  # noqa: E402
    COMPETITIONS,
    CSV_HEADER,
    CorrespondanceError,
)

import httpx  # noqa: E402
from provider.base import ProviderClub, ProviderMatch  # noqa: E402
from provider.football_data import FootballDataProvider  # noqa: E402

BASE_URL = "https://api.test/v4"
TEST_API_KEY = "fake-key-db04b-never-real"
SEASON = 2024
CURRENT_SEASON = 2025

# Identifiants football-data.org v4 (même table que provider/football_data.py).
COMPETITION_IDS = {"PL": 2021, "PD": 2014, "BL1": 2002, "FL1": 2015, "SA": 2019}

# Deux clubs fictifs par compétition ; ids uniques sur toutes les compétitions.
TEAMS_BY_COMPETITION: dict[str, list[tuple[int, str]]] = {
    "PL": [(10, "Alpha API"), (11, "Beta API")],
    "PD": [(20, "Delta API"), (21, "Echo API")],
    "BL1": [(30, "Foxtrot API"), (31, "Golf API")],
    "FL1": [(40, "Hotel API"), (41, "India API")],
    "SA": [(50, "Juliet API"), (51, "Kilo API")],
}

# Cinq matchs PL utilisés pour l'empreinte (mêmes scores que la base locale).
SCORES = [(1, 0), (2, 1), (3, 0), (4, 2), (2, 0)]
API_BASE_DAY = date(2024, 8, 10)


# ---------------------------------------------------------------------------
# Helpers : base SQLite temporaire
# ---------------------------------------------------------------------------


def _sqlite_url(database_path: Path) -> str:
    return f"sqlite:///{database_path.as_posix()}"


@pytest.fixture()
def database(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_db04b.db"
    url = _sqlite_url(database_path)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv(
        "CORS_ORIGINS",
        f"{PROD_ORIGIN},http://localhost:5500,http://127.0.0.1:5500",
    )
    monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)
    monkeypatch.delenv("API_MIN_INTERVAL", raising=False)

    db.dispose_engine()
    try:
        db.init_db()
        yield database_path
    finally:
        db.dispose_engine()


@pytest.fixture(autouse=True)
def _dispose_db_engine():
    db.dispose_engine()
    try:
        yield
    finally:
        db.dispose_engine()


@contextmanager
def _session_for(database_path: Path) -> Iterator[sa.orm.Session]:
    engine = sa.create_engine(_sqlite_url(database_path))
    try:
        with sa.orm.Session(engine, expire_on_commit=False) as session:
            yield session
            session.commit()
    finally:
        engine.dispose()


def _add_club(session: sa.orm.Session, name: str, country: str) -> db.Club:
    club = db.Club(name=name, country=country)
    session.add(club)
    session.flush()
    return club


def _add_competition(session: sa.orm.Session, code: str) -> db.Competition:
    competition = db.Competition(code=code, name=f"Compétition {code}")
    session.add(competition)
    session.flush()
    return competition


def _add_season(session: sa.orm.Session, competition: db.Competition, start_year: int) -> db.Season:
    season = db.Season(
        competition_id=competition.id,
        start_year=start_year,
        label=f"{start_year}-{start_year + 1}",
    )
    session.add(season)
    session.flush()
    return season


def _api_utc_date(offset: int) -> str:
    day = API_BASE_DAY + timedelta(days=offset)
    return f"{day.isoformat()}T15:00:00Z"


def _add_match(
    session: sa.orm.Session,
    season: db.Season,
    home: db.Club,
    away: db.Club,
    *,
    offset: int,
    home_score: int,
    away_score: int,
) -> db.Match:
    day = API_BASE_DAY + timedelta(days=offset)
    kickoff = datetime(day.year, day.month, day.day, 15, 0, tzinfo=timezone.utc)
    match = db.Match(
        season_id=season.id,
        home_club_id=home.id,
        away_club_id=away.id,
        match_date=day,
        kickoff_utc=kickoff,
        status="FINISHED",
        home_score=home_score,
        away_score=away_score,
    )
    session.add(match)
    session.flush()
    return match


def _seed_fingerprint_database(database: Path) -> None:
    """Saison 2024 PL : 5 matchs locaux permettant l'empreinte (clubs 10/11)."""
    with _session_for(database) as session:
        pl = _add_competition(session, "PL")
        season = _add_season(session, pl, SEASON)
        alpha = _add_club(session, "Alpha United", "Testland")
        sparring = _add_club(session, "Sparring Partner", "Testland")
        for offset, (home_score, away_score) in enumerate(SCORES):
            _add_match(
                session,
                season,
                alpha,
                sparring,
                offset=offset,
                home_score=home_score,
                away_score=away_score,
            )


# ---------------------------------------------------------------------------
# Helpers : payloads JSON et transport simulé
# ---------------------------------------------------------------------------


def _teams_payload(teams: list[tuple[int, str]]) -> dict[str, Any]:
    return {
        "teams": [
            {
                "id": team_id,
                "name": name,
                "shortName": f"SN{team_id}",
                "area": {"name": "Testland"},
            }
            for team_id, name in teams
        ]
    }


def _raw_match(
    match_id: int,
    competition_id: int,
    utc_date: str | None,
    home_id: int,
    away_id: int,
    home_score: int,
    away_score: int,
    *,
    status: str = "FINISHED",
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": match_id,
        "competition": {"id": competition_id},
        "status": status,
        "score": {
            "duration": "REGULAR",
            "fullTime": {"home": home_score, "away": away_score},
        },
        "homeTeam": {"id": home_id, "name": f"Team {home_id}"},
        "awayTeam": {"id": away_id, "name": f"Team {away_id}"},
    }
    if utc_date is not None:
        item["utcDate"] = utc_date
    return item


def _pl_matches_payload() -> dict[str, Any]:
    matches = [
        _raw_match(
            1000 + offset,
            COMPETITION_IDS["PL"],
            _api_utc_date(offset),
            10,
            11,
            home_score,
            away_score,
        )
        for offset, (home_score, away_score) in enumerate(SCORES)
    ]
    return {"matches": matches}


def _base_responses(failing: tuple[str, int] | None = None) -> dict[str, tuple[int, dict[str, Any] | None]]:
    """Réponses minimales valides.

    ``failing = (code, statut)`` : la compétition ``code`` renvoie ce statut
    sur son appel ``/matches`` (corps vide). Les autres compétitions renvoient
    200 ; PL renvoie 5 matchs FINISHED (empreinte), les autres une liste vide.
    """
    responses: dict[str, tuple[int, dict[str, Any] | None]] = {}
    for code, teams in TEAMS_BY_COMPETITION.items():
        competition_id = COMPETITION_IDS[code]
        responses[f"/v4/competitions/{competition_id}/teams"] = (
            200,
            _teams_payload(teams),
        )
    for code in COMPETITIONS:
        competition_id = COMPETITION_IDS[code]
        path = f"/v4/competitions/{competition_id}/matches"
        if failing is not None and failing[0] == code:
            responses[path] = (failing[1], None)
        elif code == "PL":
            responses[path] = (200, _pl_matches_payload())
        else:
            responses[path] = (200, {"matches": []})
    return responses


class _RecordingMockTransport:
    """Handler httpx.MockTransport : enregistre chaque requête et répond.

    ``responses`` associe un chemin (``request.url.path``) à un couple
    ``(statut, payload JSON ou None)``.
    """

    def __init__(self, responses: dict[str, tuple[int, dict[str, Any] | None]]) -> None:
        self.responses = responses
        self.requests: list[httpx.Request] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = request.url.path
        if key not in self.responses:
            raise AssertionError(
                f"Aucune réponse simulée prévue pour {request.method} {request.url}"
            )
        status, payload = self.responses[key]
        if payload is None:
            return httpx.Response(status)
        return httpx.Response(status, json=payload)


async def _no_sleep(delay: float) -> None:
    """Sleep no-op : aucune attente réelle dans les tests."""
    return None


def _provider_for(transport: _RecordingMockTransport, *, max_retries: int = 0):
    client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
    provider = FootballDataProvider(
        client=client,
        base_url=BASE_URL,
        api_key=TEST_API_KEY,
        min_interval=0.0,
        max_retries=max_retries,
        sleep=_no_sleep,
    )
    return provider, client


@contextmanager
def _mock_provider(
    responses: dict[str, tuple[int, dict[str, Any] | None]], *, max_retries: int = 0
):
    transport = _RecordingMockTransport(responses)
    provider, client = _provider_for(transport, max_retries=max_retries)
    try:
        yield provider, transport
    finally:
        asyncio.run(client.aclose())


def _spy_aclose(provider: FootballDataProvider) -> dict[str, int]:
    """Compte les appels à aclose() sans changer le comportement."""
    calls = {"count": 0}
    original = provider.aclose

    async def spy() -> None:
        calls["count"] += 1
        await original()

    provider.aclose = spy  # type: ignore[method-assign]
    return calls


# ---------------------------------------------------------------------------
# Helpers : exécution et lecture CSV
# ---------------------------------------------------------------------------


def _run(
    database_path: Path,
    provider: Any,
    out_path: Path,
    *,
    season: int = SEASON,
    current_season: int = CURRENT_SEASON,
):
    stdout = io.StringIO()
    stderr = io.StringIO()
    rows = correspondance.run_correspondance(
        season,
        current_season,
        out_path,
        database_url=_sqlite_url(database_path),
        provider=provider,
        out_stream=stdout,
        err_stream=stderr,
    )
    return rows, stdout.getvalue(), stderr.getvalue()


def _read_csv(path: Path):
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "BOM UTF-8 attendu"
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        data = [row for row in reader]
    return raw, header, data


def _rows_dict(path: Path) -> list[dict[str, str]]:
    _, header, data = _read_csv(path)
    assert header == CSV_HEADER
    for row in data:
        assert len(row) == len(CSV_HEADER)
    return [dict(zip(header, row)) for row in data]


def _by_provider_id(path: Path) -> dict[str, dict[str, str]]:
    rows = _rows_dict(path)
    result: dict[str, dict[str, str]] = {}
    for row in rows:
        assert row["provider_id"] not in result
        result[row["provider_id"]] = row
    return result


_PER_COMPETITION_TEAMS = re.compile(r"^/v4/competitions/\d+/teams$")
_PER_COMPETITION_MATCHES = re.compile(r"^/v4/competitions/\d+/matches$")


# ---------------------------------------------------------------------------
# a. run_correspondance avec le vrai fournisseur sur MockTransport
# ---------------------------------------------------------------------------


def test_run_correspondance_sends_season_per_competition(database, tmp_path):
    """Chemins et paramètres réellement envoyés par run_correspondance."""
    _seed_fingerprint_database(database)
    responses = _base_responses()
    out_path = tmp_path / "correspondance.csv"

    with _mock_provider(responses) as (provider, transport):
        aclose_calls = _spy_aclose(provider)
        rows, stdout, stderr = _run(database, provider, out_path)

    # 10 requêtes : 5 teams puis 5 matches, une par compétition, dans l'ordre.
    paths = [request.url.path for request in transport.requests]
    expected_paths: list[str] = []
    for code in COMPETITIONS:
        expected_paths.append(f"/v4/competitions/{COMPETITION_IDS[code]}/teams")
    for code in COMPETITIONS:
        expected_paths.append(f"/v4/competitions/{COMPETITION_IDS[code]}/matches")
    assert paths == expected_paths
    assert len(transport.requests) == 10

    # Aucun dateFrom/dateTo ; seul paramètre : season, avec la bonne valeur.
    for request in transport.requests:
        params = dict(request.url.params)
        assert "dateFrom" not in params, request.url
        assert "dateTo" not in params, request.url
        assert set(params) <= {"season"}, request.url
        if request.url.path.endswith("/teams"):
            assert params == {"season": str(CURRENT_SEASON)}, request.url
        else:
            assert params == {"season": str(SEASON)}, request.url

    # Aucun appel /matches global (chemin exact interdit) ; un par compétition.
    assert "/matches" not in paths
    assert "/v4/matches" not in paths
    matches_paths = [path for path in paths if path.endswith("/matches")]
    assert len(matches_paths) == 5
    assert all(_PER_COMPETITION_MATCHES.match(path) for path in matches_paths)
    teams_paths = [path for path in paths if path.endswith("/teams")]
    assert len(teams_paths) == 5
    assert all(_PER_COMPETITION_TEAMS.match(path) for path in teams_paths)

    # CSV créé, empreinte fonctionnelle, aucun avertissement.
    assert out_path.exists()
    assert stderr == ""
    assert aclose_calls["count"] == 0, "aclose() ne doit pas être appelé sur un provider injecté"

    rows_by_id = _by_provider_id(out_path)
    assert len(rows_by_id) == 10
    alpha_row = rows_by_id["10"]
    assert alpha_row["competition"] == "PL"
    assert alpha_row["methode"] == "empreinte"
    assert alpha_row["confiance"] == "certain"
    assert alpha_row["club_name"] == "Alpha United"
    assert alpha_row["country"] == "Testland"
    assert alpha_row["matchs_concordants"] == "5"
    sparring_row = rows_by_id["11"]
    assert sparring_row["methode"] == "empreinte"
    assert sparring_row["confiance"] == "certain"
    assert sparring_row["club_name"] == "Sparring Partner"
    assert sparring_row["matchs_concordants"] == "5"

    assert len(rows) == 10
    assert stdout == (
        "deja_lie: 0\n"
        "certain: 2\n"
        "probable: 0\n"
        "a_valider: 0\n"
        "absent_de_la_base: 8\n"
    )


# ---------------------------------------------------------------------------
# b. get_competition_clubs sans saison : requête inchangée
# ---------------------------------------------------------------------------


async def test_get_competition_clubs_without_season_sends_no_params():
    responses = {
        "/v4/competitions/2021/teams": (200, _teams_payload([(10, "Alpha API")]))
    }
    transport = _RecordingMockTransport(responses)
    provider, client = _provider_for(transport)
    try:
        clubs = await provider.get_competition_clubs("PL")
    finally:
        await client.aclose()

    assert len(clubs) == 1
    assert isinstance(clubs[0], ProviderClub)
    assert clubs[0].provider_id == "10"
    assert len(transport.requests) == 1
    request = transport.requests[0]
    assert request.url.path == "/v4/competitions/2021/teams"
    # Requêtes inchangées : aucun paramètre, pas même season=None.
    assert dict(request.url.params) == {}
    assert "season" not in request.url.params
    assert not request.url.query  # bytes ou str selon la version d'httpx


async def test_get_competition_clubs_with_season_sends_only_season():
    responses = {
        "/v4/competitions/2021/teams": (200, _teams_payload([(10, "Alpha API")]))
    }
    transport = _RecordingMockTransport(responses)
    provider, client = _provider_for(transport)
    try:
        clubs = await provider.get_competition_clubs("PL", season=2025)
    finally:
        await client.aclose()

    assert len(clubs) == 1
    assert len(transport.requests) == 1
    request = transport.requests[0]
    assert request.url.path == "/v4/competitions/2021/teams"
    assert dict(request.url.params) == {"season": "2025"}


# ---------------------------------------------------------------------------
# c. get_season_matches : chemin, paramètre season seul, parsing, tri
# ---------------------------------------------------------------------------


async def test_get_season_matches_path_params_and_parsing():
    payload = {
        "matches": [
            # Désordre volontaire : le match du 1er septembre avant celui du
            # 10 août -> le tri UTC doit inverser.
            _raw_match(1, 2021, "2024-09-01T15:00:00Z", 10, 11, 2, 1),
            _raw_match(2, 2021, "2024-08-10T15:00:00Z", 10, 11, 1, 0),
            # utcDate absent -> ignoré.
            _raw_match(3, 2021, None, 10, 11, 1, 0),
            # utcDate vide -> ignoré.
            _raw_match(5, 2021, "", 10, 11, 1, 0),
            # Compétition non prise en charge -> ignorée.
            _raw_match(4, 9999, "2024-08-20T15:00:00Z", 10, 11, 1, 0),
        ]
    }
    responses = {"/v4/competitions/2021/matches": (200, payload)}
    transport = _RecordingMockTransport(responses)
    provider, client = _provider_for(transport)
    try:
        matches = await provider.get_season_matches("PL", SEASON)
    finally:
        await client.aclose()

    assert len(transport.requests) == 1
    request = transport.requests[0]
    assert request.url.path == "/v4/competitions/2021/matches"
    # Seul paramètre : season.
    assert dict(request.url.params) == {"season": "2024"}

    # utcDate obligatoire (absent/vide ignorés), compétition inconnue ignorée,
    # tri croissant par date UTC.
    assert len(matches) == 2
    assert all(isinstance(match, ProviderMatch) for match in matches)
    assert [match.utc_date for match in matches] == [
        "2024-08-10T15:00:00Z",
        "2024-09-01T15:00:00Z",
    ]
    assert all(match.competition_code == "PL" for match in matches)
    assert matches[0].home_score == 1
    assert matches[0].away_score == 0
    assert matches[0].home_team_id == 10
    assert matches[0].away_team_id == 11
    assert matches[1].home_score == 2
    assert matches[1].away_score == 1


async def test_get_season_matches_unknown_code_raises_without_request():
    transport = _RecordingMockTransport({})
    provider, client = _provider_for(transport)
    try:
        with pytest.raises(ValueError):
            await provider.get_season_matches("XX", SEASON)
    finally:
        await client.aclose()
    assert transport.requests == []


# ---------------------------------------------------------------------------
# d. 400 / 403 sur les matchs d'une compétition : poursuite par compétition
# ---------------------------------------------------------------------------


def _seed_partial_failure_database(database: Path) -> None:
    """Saison 2024 : PL, PD et SA avec 5 matchs locaux chacun (empreinte)."""
    with _session_for(database) as session:
        for code, home_name, away_name in (
            ("PL", "Alpha Local Name", "Alpha Sparring"),
            ("PD", "Bravo Local Name", "Bravo Sparring"),
            ("SA", "Juliet Local", "Sparring SA"),
        ):
            competition = _add_competition(session, code)
            season = _add_season(session, competition, SEASON)
            home = _add_club(session, home_name, "Testland")
            away = _add_club(session, away_name, "Testland")
            for offset, (home_score, away_score) in enumerate(SCORES):
                _add_match(
                    session,
                    season,
                    home,
                    away,
                    offset=offset,
                    home_score=home_score,
                    away_score=away_score,
                )


def _season_matches_payload(
    code: str, club_id: int, opponent_id: int, match_base: int
) -> dict[str, Any]:
    """5 matchs FINISHED (club_id contre opponent_id) pour l'empreinte."""
    return {
        "matches": [
            _raw_match(
                match_base + offset,
                COMPETITION_IDS[code],
                _api_utc_date(offset),
                club_id,
                opponent_id,
                home_score,
                away_score,
            )
            for offset, (home_score, away_score) in enumerate(SCORES)
        ]
    }


def _partial_failure_responses(
    failing_code: str, failing_status: int
) -> dict[str, tuple[int, dict[str, Any] | None]]:
    """Réponses du scénario (d).

    PL et PD ont un club dont le nom normalise vers un club local
    (correspondance par nom) ; SA a deux clubs résolus par empreinte. La
    compétition ``failing_code`` renvoie ``failing_status`` sur /matches ;
    les autres compétitions saines renvoient leurs 5 matchs.
    """
    responses: dict[str, tuple[int, dict[str, Any] | None]] = {}
    teams = {
        "PL": [(10, "Alpha Local Name FC")],
        "PD": [(20, "Bravo Local Name FC")],
        "BL1": [],
        "FL1": [],
        "SA": [(50, "Juliet API"), (51, "Kilo API")],
    }
    healthy_matches = {
        "PL": _season_matches_payload("PL", 10, 900, 3100),
        "PD": _season_matches_payload("PD", 20, 901, 3200),
        "SA": _season_matches_payload("SA", 50, 51, 3300),
    }
    for code in COMPETITIONS:
        competition_id = COMPETITION_IDS[code]
        responses[f"/v4/competitions/{competition_id}/teams"] = (
            200,
            _teams_payload(teams[code]),
        )
    for code in COMPETITIONS:
        competition_id = COMPETITION_IDS[code]
        path = f"/v4/competitions/{competition_id}/matches"
        if code == failing_code:
            responses[path] = (failing_status, None)
        elif code in healthy_matches:
            responses[path] = (200, healthy_matches[code])
        else:
            responses[path] = (200, {"matches": []})
    return responses


@pytest.mark.parametrize(
    ("failing_code", "failing_status"),
    [("PL", 400), ("PD", 403)],
)
def test_client_error_on_one_competition_matches_continues(
    database, tmp_path, failing_code, failing_status
):
    """PL (400) ou PD (403) en échec : les autres compétitions continuent."""
    _seed_partial_failure_database(database)
    responses = _partial_failure_responses(failing_code, failing_status)
    out_path = tmp_path / "correspondance.csv"

    with _mock_provider(responses) as (provider, transport):
        aclose_calls = _spy_aclose(provider)
        rows, stdout, stderr = _run(database, provider, out_path)

    # Aucun CorrespondanceError : la commande se termine normalement.
    assert out_path.exists()
    assert aclose_calls["count"] == 0

    # Avertissement stderr unique nommant uniquement la compétition en échec.
    assert stderr.count("refusée par l'API") == 1
    assert f"compétition {failing_code}" in stderr
    assert f"Saison {SEASON}" in stderr
    if failing_status == 403:
        # ProviderAccessDenied levé par le fournisseur réel.
        assert "HTTP 403" in stderr
    else:
        # ProviderError 4xx : message exact du fournisseur réel.
        assert "Requête refusée par le fournisseur (HTTP 400)." in stderr
    for other in COMPETITIONS:
        if other != failing_code:
            assert f"compétition {other}" not in stderr

    # Les 5 appels matchs ont bien été émis (compétition en échec incluse).
    matches_paths = [
        request.url.path
        for request in transport.requests
        if request.url.path.endswith("/matches")
    ]
    assert len(matches_paths) == 5

    # Les autres compétitions gardent leurs matchs : empreinte fonctionnelle.
    rows_by_id = _by_provider_id(out_path)
    healthy_code = "PD" if failing_code == "PL" else "PL"
    healthy_row = rows_by_id["20" if healthy_code == "PD" else "10"]
    assert healthy_row["competition"] == healthy_code
    assert healthy_row["methode"] == "empreinte"
    assert healthy_row["confiance"] == "certain"
    assert healthy_row["club_name"] == (
        "Bravo Local Name" if healthy_code == "PD" else "Alpha Local Name"
    )
    assert healthy_row["matchs_concordants"] == "5"
    juliet_row = rows_by_id["50"]
    assert juliet_row["competition"] == "SA"
    assert juliet_row["methode"] == "empreinte"
    assert juliet_row["confiance"] == "certain"
    assert juliet_row["club_name"] == "Juliet Local"
    assert juliet_row["matchs_concordants"] == "5"
    sparring_row = rows_by_id["51"]
    assert sparring_row["confiance"] == "certain"
    assert sparring_row["club_name"] == "Sparring SA"
    assert sparring_row["matchs_concordants"] == "5"

    # Le club de la compétition en échec reste en correspondance par nom.
    failing_row = rows_by_id["10" if failing_code == "PL" else "20"]
    assert failing_row["competition"] == failing_code
    assert failing_row["methode"] == "nom"
    assert failing_row["confiance"] == "probable"
    assert failing_row["club_name"] == (
        "Alpha Local Name" if failing_code == "PL" else "Bravo Local Name"
    )
    assert failing_row["matchs_concordants"] == "0"

    assert len(rows) == 4  # PL 1 club + PD 1 club + SA 2 clubs
    assert stdout == (
        "deja_lie: 0\n"
        "certain: 3\n"
        "probable: 1\n"
        "a_valider: 0\n"
        "absent_de_la_base: 0\n"
    )


# ---------------------------------------------------------------------------
# e. 429 / 500 persistants sur les matchs : CorrespondanceError, aucun fichier
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status", [429, 500])
def test_persistent_error_on_matches_raises_without_files(
    database, tmp_path, status
):
    _seed_fingerprint_database(database)
    responses = _base_responses(failing=("PL", status))
    out_path = tmp_path / "jamais_cree.csv"

    before = sorted(path.name for path in tmp_path.iterdir())
    with _mock_provider(responses, max_retries=0) as (provider, transport):
        aclose_calls = _spy_aclose(provider)
        with pytest.raises(CorrespondanceError) as excinfo:
            _run(database, provider, out_path)

    message = str(excinfo.value)
    # Message explicite : compétition, saison, cause ; ni URL complète, ni clé.
    assert "PL" in message
    assert str(SEASON) in message
    if status == 429:
        assert "Limite de débit du fournisseur atteinte." in message
    else:
        assert "Fournisseur indisponible (HTTP 500)." in message
    assert TEST_API_KEY not in message
    assert "api.test" not in message
    assert "https://" not in message
    assert "http://" not in message

    # Aucun fichier créé : ni CSV, ni autre.
    assert not out_path.exists()
    after = sorted(path.name for path in tmp_path.iterdir())
    assert after == before

    # Le fournisseur injecté n'est jamais fermé, même en erreur.
    assert aclose_calls["count"] == 0

    # Les clubs ont été chargés (5 appels teams), puis un seul appel matchs
    # (PL, en échec) : la commande s'arrête à la première compétition.
    teams_paths = [
        request.url.path
        for request in transport.requests
        if request.url.path.endswith("/teams")
    ]
    assert len(teams_paths) == 5
    matches_paths = [
        request.url.path
        for request in transport.requests
        if request.url.path.endswith("/matches")
    ]
    assert matches_paths == ["/v4/competitions/2021/matches"]