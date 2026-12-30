"""Tests DB-04 : correspondance clubs football-data.org -> clubs locaux.

Aucun réseau : un faux fournisseur asynchrone est injecté dans
``correspondance.run_correspondance``. Chaque test utilise une base SQLite
temporaire créée par ``db.init_db()`` (même méthode que les autres tests de
``Tests/``) et uniquement des clubs/pays fictifs.
"""

from __future__ import annotations

import asyncio
import csv
import io
import os
import sys
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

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
import match_clubs  # noqa: E402
from importers import correspondance  # noqa: E402
from importers.correspondance import (  # noqa: E402
    COMPETITIONS,
    CSV_HEADER,
    PROVIDER_NAME,
    CorrespondanceError,
    neutralize_csv_cell,
    normalize_country,
    normalize_name,
    season_window,
)
from importers.football_data_uk import ImporterError  # noqa: E402
from provider.base import (  # noqa: E402
    ProviderAccessDenied,
    ProviderClub,
    ProviderMatch,
)

SEASON = 2024
CURRENT_SEASON = 2025
DATA_PROVIDER = "football-data"
REMOTE_DATABASE_URL = (
    "postgresql://user:motdepasse@db.remote.example.com:5432/pitchside"
)


def _sqlite_url(database_path: Path) -> str:
    return f"sqlite:///{database_path.as_posix()}"


@pytest.fixture()
def database(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_correspondance.db"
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


# ---------------------------------------------------------------------------
# Helpers : base SQLite temporaire
# ---------------------------------------------------------------------------


@contextmanager
def _session_for(database_path: Path) -> Iterator[sa.orm.Session]:
    engine = sa.create_engine(_sqlite_url(database_path))
    try:
        with sa.orm.Session(engine, expire_on_commit=False) as session:
            yield session
            session.commit()
    finally:
        engine.dispose()


def _add_club(
    session: sa.orm.Session,
    name: str,
    country: str | None,
    *,
    short_name: str | None = None,
) -> db.Club:
    club = db.Club(name=name, country=country, short_name=short_name)
    session.add(club)
    session.flush()
    return club


def _add_external_id(
    session: sa.orm.Session,
    club: db.Club,
    provider_id: str,
    *,
    provider: str = DATA_PROVIDER,
) -> db.ClubExternalId:
    external = db.ClubExternalId(
        club_id=club.id, provider=provider, provider_id=provider_id
    )
    session.add(external)
    session.flush()
    return external


def _add_competition(
    session: sa.orm.Session,
    code: str,
    *,
    name: str | None = None,
    country: str | None = None,
) -> db.Competition:
    competition = db.Competition(
        code=code, name=name or f"Compétition {code}", country=country
    )
    session.add(competition)
    session.flush()
    return competition


def _add_season(
    session: sa.orm.Session,
    competition: db.Competition,
    start_year: int,
) -> db.Season:
    season = db.Season(
        competition_id=competition.id,
        start_year=start_year,
        label=f"{start_year}-{start_year + 1}",
    )
    session.add(season)
    session.flush()
    return season


def _match_day(offset: int) -> date:
    return date(2024, 7, 15) + timedelta(days=offset)


def _add_match(
    session: sa.orm.Session,
    season: db.Season,
    home: db.Club,
    away: db.Club,
    *,
    offset: int,
    home_score: int | None,
    away_score: int | None,
    status: str = "FINISHED",
    with_kickoff: bool = True,
) -> db.Match:
    day = _match_day(offset)
    kickoff = (
        datetime(day.year, day.month, day.day, 15, 0, tzinfo=timezone.utc)
        if with_kickoff
        else None
    )
    match = db.Match(
        season_id=season.id,
        home_club_id=home.id,
        away_club_id=away.id,
        match_date=day,
        kickoff_utc=kickoff,
        status=status,
        home_score=home_score,
        away_score=away_score,
    )
    session.add(match)
    session.flush()
    return match


def _api_match(
    provider_id: str | int,
    competition_code: str,
    offset: int,
    home_team_id: int,
    away_team_id: int,
    home_score: int | None,
    away_score: int | None,
    *,
    status: str = "FINISHED",
) -> ProviderMatch:
    day = _match_day(offset)
    return ProviderMatch(
        provider_id=str(provider_id),
        competition_code=competition_code,
        utc_date=f"{day.isoformat()}T15:00:00Z",
        status=status,
        home_team_id=home_team_id,
        away_team_id=away_team_id,
        home_score=home_score,
        away_score=away_score,
    )


def _club(
    provider_id: str,
    name: str,
    *,
    short_name: str | None = None,
    country: str | None = "Testland",
    tla: str | None = None,
) -> ProviderClub:
    return ProviderClub(
        provider_id=provider_id,
        name=name,
        short_name=short_name,
        country=country,
        tla=tla,
    )


class FakeProvider:
    """Faux fournisseur asynchrone ; aucun accès réseau."""

    name = DATA_PROVIDER

    def __init__(
        self,
        clubs_by_competition: dict[str, list[ProviderClub]] | None = None,
        matches: list[ProviderMatch] | None = None,
        matches_error: BaseException | None = None,
        matches_errors: dict[str, BaseException] | None = None,
    ) -> None:
        self.clubs_by_competition = {
            code: list(clubs)
            for code, clubs in (clubs_by_competition or {}).items()
        }
        self.matches = list(matches or [])
        self.matches_by_competition: dict[str, list[ProviderMatch]] = {}
        for match in self.matches:
            self.matches_by_competition.setdefault(
                match.competition_code, []
            ).append(match)
        self.matches_error = matches_error
        self.matches_errors = dict(matches_errors or {})
        # Chaque appel enregistre la compétition et la saison reçue.
        self.competition_calls: list[tuple[str, int | None]] = []
        self.match_calls: list[tuple[str, int]] = []
        self.aclose_calls = 0

    async def get_competition_clubs(
        self, competition_code: str, season: int | None = None
    ) -> list[ProviderClub]:
        self.competition_calls.append((competition_code, season))
        return list(self.clubs_by_competition.get(competition_code, []))

    async def get_season_matches(
        self, code: str, season: int
    ) -> list[ProviderMatch]:
        self.match_calls.append((code, season))
        if code in self.matches_errors:
            raise self.matches_errors[code]
        if self.matches_error is not None:
            raise self.matches_error
        return list(self.matches_by_competition.get(code, []))

    async def aclose(self) -> None:
        self.aclose_calls += 1


# ---------------------------------------------------------------------------
# Helpers : exécution et lecture CSV
# ---------------------------------------------------------------------------


def _run(
    database_path: Path,
    provider,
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


# ---------------------------------------------------------------------------
# Contrat exposé
# ---------------------------------------------------------------------------


def test_contract_symbols_and_constants():
    assert issubclass(CorrespondanceError, Exception)
    assert PROVIDER_NAME == "football-data"
    assert tuple(COMPETITIONS) == ("PL", "PD", "BL1", "FL1", "SA")
    assert CSV_HEADER == [
        "competition",
        "provider_id",
        "api_name",
        "api_short",
        "api_tla",
        "club_name",
        "country",
        "methode",
        "confiance",
        "matchs_concordants",
        "decision",
    ]
    assert callable(correspondance.normalize_name)
    assert callable(correspondance.normalize_country)
    assert callable(correspondance.neutralize_csv_cell)
    assert callable(correspondance.season_window)
    assert callable(correspondance.run_correspondance)
    assert isinstance(match_clubs.build_parser(), object)
    assert callable(match_clubs.main)


def test_season_window():
    assert season_window(2024) == (date(2024, 7, 1), date(2025, 6, 30))
    assert season_window(2025) == (date(2025, 7, 1), date(2026, 6, 30))


def test_neutralize_csv_cell_direct():
    assert neutralize_csv_cell("=1+1") == "'=1+1"
    assert neutralize_csv_cell("+cmd") == "'+cmd"
    assert neutralize_csv_cell("-2+3") == "'-2+3"
    assert neutralize_csv_cell("@SUM") == "'@SUM"
    assert neutralize_csv_cell("  =x") == "'  =x"
    assert neutralize_csv_cell(None) == ""
    assert neutralize_csv_cell("texte sûr") == "texte sûr"


# ---------------------------------------------------------------------------
# 1. Chaque statut, CSV, résumé, tri, appels provider, aclose
# ---------------------------------------------------------------------------


def test_all_statuses_csv_summary_sorting_and_provider_calls(database, tmp_path):
    scores = [(1, 0), (2, 1), (3, 0), (4, 2), (2, 0)]
    with _session_for(database) as session:
        pl = _add_competition(session, "PL")
        season = _add_season(session, pl, SEASON)

        club_lie = _add_club(session, "Club Lie Local", "Fictland")
        _add_external_id(session, club_lie, "100")

        beta = _add_club(session, "Beta Local", "Fictland")
        beta_opponent = _add_club(session, "Beta Opponent", "Fictland")

        _add_club(session, "Gamma Athletic", "Fictland")
        _add_club(session, "Delta FC", "Fictland")
        _add_club(session, "Delta", "Fictland")

        api_matches = []
        for offset, (home_score, away_score) in enumerate(scores):
            _add_match(
                session,
                season,
                beta,
                beta_opponent,
                offset=offset,
                home_score=home_score,
                away_score=away_score,
            )
            api_matches.append(
                _api_match(
                    200,
                    "PL",
                    offset,
                    200,
                    999,
                    home_score,
                    away_score,
                )
            )

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [
                _club("100", "Club Lie API", short_name="Lie", tla="LIE"),
                _club("200", "Beta API Name", short_name="Beta API", tla="BTA"),
            ],
            "PD": [
                _club(
                    "300",
                    "Gamma Athletic FC",
                    short_name="Gamma",
                    country="Fictland",
                    tla="GAM",
                )
            ],
            "BL1": [
                _club(
                    "400",
                    "Delta FC",
                    short_name="Delta",
                    country="Fictland",
                    tla="DEL",
                )
            ],
            "FL1": [
                _club(
                    "500",
                    "Omega Nowhere",
                    short_name="Omega",
                    country="Nowhere",
                    tla="OME",
                )
            ],
            "SA": [
                _club(
                    "20",
                    "Zeta Nowhere",
                    short_name="Zeta",
                    country="Nowhere",
                    tla="ZET",
                ),
                _club(
                    "3",
                    "Zeta Nowhere",
                    short_name="Zeta",
                    country="Nowhere",
                    tla="ZET",
                ),
            ],
        },
        matches=api_matches,
    )
    out_path = tmp_path / "correspondance.csv"

    rows, stdout, stderr = _run(database, provider, out_path)

    assert provider.competition_calls == [
        (code, CURRENT_SEASON) for code in COMPETITIONS
    ]
    assert provider.match_calls == [(code, SEASON) for code in COMPETITIONS]
    assert provider.aclose_calls == 0, "aclose() ne doit pas être appelé sur un provider injecté"
    assert stderr == ""

    raw, header, data = _read_csv(out_path)
    assert raw.startswith(b"\xef\xbb\xbf")
    assert header == CSV_HEADER
    assert len(data) == 7
    assert len(rows) == 7

    # Tri : compétitions (ordre PL, PD, BL1, FL1, SA) puis api_name.casefold()
    # puis provider_id.
    assert [dict(zip(header, row))["provider_id"] for row in data] == [
        "200",
        "100",
        "300",
        "400",
        "500",
        "20",
        "3",
    ]

    rows_by_id = _by_provider_id(out_path)

    deja_lie = rows_by_id["100"]
    assert deja_lie["competition"] == "PL"
    assert deja_lie["methode"] == "identifiant"
    assert deja_lie["confiance"] == "deja_lie"
    assert deja_lie["club_name"] == "Club Lie Local"
    assert deja_lie["country"] == "Fictland"
    assert deja_lie["matchs_concordants"] == "0"
    assert deja_lie["decision"] == ""

    certain = rows_by_id["200"]
    assert certain["competition"] == "PL"
    assert certain["methode"] == "empreinte"
    assert certain["confiance"] == "certain"
    assert certain["club_name"] == "Beta Local"
    assert certain["country"] == "Fictland"
    assert certain["matchs_concordants"] == "5"
    assert certain["decision"] == ""
    assert certain["api_short"] == "Beta API"
    assert certain["api_tla"] == "BTA"

    probable = rows_by_id["300"]
    assert probable["competition"] == "PD"
    assert probable["methode"] == "nom"
    assert probable["confiance"] == "probable"
    assert probable["club_name"] == "Gamma Athletic"
    assert probable["country"] == "Fictland"
    assert probable["matchs_concordants"] == "0"
    assert probable["decision"] == ""

    a_valider = rows_by_id["400"]
    assert a_valider["competition"] == "BL1"
    assert a_valider["methode"] == "nom"
    assert a_valider["confiance"] == "a_valider"
    assert a_valider["club_name"] == ""
    assert a_valider["country"] == "Fictland"
    assert a_valider["matchs_concordants"] == "0"
    assert a_valider["decision"] == ""

    absent = rows_by_id["500"]
    assert absent["competition"] == "FL1"
    assert absent["methode"] == "aucune"
    assert absent["confiance"] == "absent_de_la_base"
    assert absent["club_name"] == ""
    assert absent["country"] == "Nowhere"
    assert absent["matchs_concordants"] == "0"
    assert absent["decision"] == ""

    # Résumé console : une ligne par statut, dans l'ordre imposé.
    assert stdout == (
        "deja_lie: 1\n"
        "certain: 1\n"
        "probable: 1\n"
        "a_valider: 1\n"
        "absent_de_la_base: 3\n"
    )


# ---------------------------------------------------------------------------
# 2. Noms différents reconnus par empreinte
# ---------------------------------------------------------------------------


def test_fingerprint_matches_different_api_and_local_names(database, tmp_path):
    scores = [(1, 0), (2, 1), (3, 0), (4, 2), (2, 0)]
    with _session_for(database) as session:
        pl = _add_competition(session, "PL")
        season = _add_season(session, pl, SEASON)
        local = _add_club(session, "Alpha United FC", "Pays Fictif")
        opponent = _add_club(session, "Sparring Partner", "Pays Fictif")

        api_matches = []
        for offset, (home_score, away_score) in enumerate(scores):
            # Le dernier match n'a pas de kickoff_utc : repli sur match_date.
            _add_match(
                session,
                season,
                local,
                opponent,
                offset=offset,
                home_score=home_score,
                away_score=away_score,
                with_kickoff=(offset != len(scores) - 1),
            )
            api_matches.append(
                _api_match(
                    777,
                    "PL",
                    offset,
                    777,
                    888,
                    home_score,
                    away_score,
                )
            )

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [
                _club(
                    "777",
                    "Club Fictif Alpha",
                    short_name="CFA",
                    country="Pays Fictif",
                    tla="CFA",
                )
            ]
        },
        matches=api_matches,
    )
    out_path = tmp_path / "empreinte.csv"

    _, stdout, stderr = _run(database, provider, out_path)

    assert stderr == ""
    assert "certain: 1" in stdout
    assert "probable: 0" in stdout

    rows = _by_provider_id(out_path)
    row = rows["777"]
    assert row["api_name"] == "Club Fictif Alpha"
    assert row["methode"] == "empreinte"
    assert row["confiance"] == "certain"
    assert row["club_name"] == "Alpha United FC"
    assert row["country"] == "Pays Fictif"
    assert row["matchs_concordants"] == "5"
    assert row["decision"] == ""
    assert provider.aclose_calls == 0


# ---------------------------------------------------------------------------
# 3. Contrôle un-à-un : jamais deux clubs API sur le même club local
# ---------------------------------------------------------------------------


def test_two_api_clubs_same_local_by_name_are_not_duplicated(database, tmp_path):
    with _session_for(database) as session:
        _add_club(session, "Delta FC", "Testland")

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [
                _club("301", "Delta", short_name="D"),
                _club("302", "Delta FC", short_name="DF"),
            ],
            # Doublon de provider_id volontaire dans une autre compétition :
            # une seule ligne doit être écrite.
            "PD": [_club("301", "Delta Bis", short_name="DB")],
        }
    )
    out_path = tmp_path / "collision_nom.csv"

    _, stdout, stderr = _run(database, provider, out_path)

    assert stderr == ""
    rows_list = _rows_dict(out_path)
    ids = [row["provider_id"] for row in rows_list]
    assert ids == ["301", "302"]  # dédupliqué par provider_id
    assert len(ids) == len(set(ids))

    rows = _by_provider_id(out_path)
    for provider_id in ("301", "302"):
        row = rows[provider_id]
        assert row["confiance"] == "a_valider"
        assert row["club_name"] == ""
        assert row["country"] == "Testland"
        assert row["decision"] == ""
    # Aucun club local retenu deux fois.
    retained = [
        row["club_name"]
        for row in rows_list
        if row["confiance"] in {"deja_lie", "certain", "probable"}
    ]
    assert "Delta FC" not in retained
    assert "a_valider: 2" in stdout
    assert "probable: 0" in stdout


def test_two_api_clubs_same_local_by_fingerprint_are_not_duplicated(
    database, tmp_path
):
    scores = [(1, 0), (2, 1), (3, 0), (4, 2), (2, 0)]
    with _session_for(database) as session:
        pl = _add_competition(session, "PL")
        season = _add_season(session, pl, SEASON)
        local = _add_club(session, "Epsilon Local", "Testland")
        opponent = _add_club(session, "Sparring Local", "Testland")

        api_matches = []
        for group, api_id in enumerate((401, 402)):
            for index, (home_score, away_score) in enumerate(scores):
                offset = group * len(scores) + index
                _add_match(
                    session,
                    season,
                    local,
                    opponent,
                    offset=offset,
                    home_score=home_score,
                    away_score=away_score,
                )
                api_matches.append(
                    _api_match(
                        api_id,
                        "PL",
                        offset,
                        api_id,
                        900 + group,
                        home_score,
                        away_score,
                    )
                )

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [
                _club("401", "Epsilon API A"),
                _club("402", "Epsilon API B"),
            ]
        },
        matches=api_matches,
    )
    out_path = tmp_path / "collision_empreinte.csv"

    _, stdout, _ = _run(database, provider, out_path)

    rows_list = _rows_dict(out_path)
    assert [row["provider_id"] for row in rows_list] == ["401", "402"]
    assert len({row["provider_id"] for row in rows_list}) == 2
    for row in rows_list:
        assert row["confiance"] == "a_valider"
        assert row["club_name"] == ""
        assert row["country"] == "Testland"
        assert row["methode"] == "empreinte"
        assert row["matchs_concordants"] == "5"
    assert "certain: 0" in stdout
    assert "a_valider: 2" in stdout


# ---------------------------------------------------------------------------
# 4. 403 sur les matchs d'une compétition : poursuite par compétition
# ---------------------------------------------------------------------------


def test_403_on_matches_continues_with_name_matching(database, tmp_path):
    with _session_for(database) as session:
        _add_club(session, "Foxtrot Club", "Testland")

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [
                _club(
                    "900",
                    "Foxtrot Club FC",
                    short_name="FOX",
                    tla="FOX",
                )
            ]
        },
        matches_errors={
            "PL": ProviderAccessDenied("Accès refusé par le fournisseur.")
        },
    )
    out_path = tmp_path / "erreur_403.csv"

    rows, stdout, stderr = _run(database, provider, out_path)

    assert provider.competition_calls == [
        (code, CURRENT_SEASON) for code in COMPETITIONS
    ]
    assert provider.match_calls == [(code, SEASON) for code in COMPETITIONS]
    assert provider.aclose_calls == 0
    assert "403" in stderr
    assert str(SEASON) in stderr
    assert "PL" in stderr
    # Seule la compétition en échec est signalée ; les autres continuent.
    assert stderr.count("403") == 1
    for other in COMPETITIONS:
        if other != "PL":
            assert f"compétition {other}" not in stderr
    assert out_path.exists()
    assert len(rows) == 1

    row = _by_provider_id(out_path)["900"]
    assert row["methode"] == "nom"
    assert row["confiance"] == "probable"
    assert row["club_name"] == "Foxtrot Club"
    assert row["country"] == "Testland"
    assert row["matchs_concordants"] == "0"
    assert "probable: 1" in stdout


# ---------------------------------------------------------------------------
# 5. Base strictement inchangée (lecture seule)
# ---------------------------------------------------------------------------


def _snapshot(database_path: Path) -> dict[str, list[tuple]]:
    engine = sa.create_engine(_sqlite_url(database_path))
    try:
        table_names = sorted(sa.inspect(engine).get_table_names())
        result: dict[str, list[tuple]] = {}
        with engine.connect() as connection:
            for table_name in table_names:
                rows = connection.execute(
                    sa.text(f'SELECT * FROM "{table_name}"')
                ).mappings().all()
                result[table_name] = sorted(
                    (
                        tuple(sorted((key, repr(value)) for key, value in row.items()))
                        for row in rows
                    ),
                    key=repr,
                )
        return result
    finally:
        engine.dispose()


def test_database_is_unchanged_after_run(database, tmp_path):
    with _session_for(database) as session:
        pl = _add_competition(session, "PL")
        season = _add_season(session, pl, SEASON)
        local = _add_club(session, "Hotel Local", "Testland", short_name="HOT")
        other = _add_club(session, "India Local", "Testland")
        _add_external_id(session, local, "800")
        session.add(db.ClubCompetition(club_id=local.id, competition_code="PL"))
        _add_match(
            session,
            season,
            local,
            other,
            offset=0,
            home_score=1,
            away_score=1,
        )
        session.flush()

    before = _snapshot(database)
    assert "clubs" in before
    assert "club_external_ids" in before
    assert "matches" in before
    clubs_before = before["clubs"]

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [
                _club("800", "Club API Externe", short_name="API"),
                _club("801", "Hotel Local", short_name="HOT"),
                _club("802", "Unknown Club", short_name="UNK"),
            ]
        }
    )
    out_path = tmp_path / "lecture_seule.csv"

    rows, _, stderr = _run(database, provider, out_path)

    assert stderr == ""
    assert len(rows) == 3
    after = _snapshot(database)
    assert after == before
    assert after["clubs"] == clubs_before
    assert len(after["clubs"]) == 2


# ---------------------------------------------------------------------------
# 6. Clé API absente des sorties ; provider par défaut ; CLI en erreur
# ---------------------------------------------------------------------------


def test_api_key_never_appears_in_csv_or_streams(
    database, tmp_path, monkeypatch, capsys
):
    key = "fake-unique-api-key-9f3c7d21-never-leak"
    monkeypatch.setenv("FOOTBALL_DATA_API_KEY", key)

    with _session_for(database) as session:
        _add_club(session, "Golf Club", "Testland")

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [_club("950", "Golf FC", short_name="GOL", tla="GOL")]
        }
    )
    out_path = tmp_path / "cle_absente.csv"

    _, stdout, stderr = _run(database, provider, out_path)

    csv_bytes = out_path.read_bytes()
    assert key.encode("utf-8") not in csv_bytes
    assert key not in csv_bytes.decode("utf-8-sig")
    assert key not in stdout
    assert key not in stderr

    # CLI en erreur contenant la clé et une URL complète : sortie nettoyée.
    def failing_run(*_args, **_kwargs):
        raise RuntimeError(
            f"échec avec la clé {key} vers "
            "postgresql://user:motdepasse@db.remote.example.com:5432/pitchside"
        )

    monkeypatch.setattr(correspondance, "run_correspondance", failing_run)
    cli_out = tmp_path / "cli_erreur.csv"
    code = match_clubs.main(
        [
            "--season",
            str(SEASON),
            "--current-season",
            str(CURRENT_SEASON),
            "--out",
            str(cli_out),
        ]
    )
    captured = capsys.readouterr()

    assert code == 1
    assert key not in captured.err
    assert key not in captured.out
    assert "motdepasse" not in captured.err
    assert "postgresql://" not in captured.err
    assert "***" in captured.err
    assert not cli_out.exists()


def test_default_provider_is_constructed_and_closed(database, tmp_path, monkeypatch):
    owned = FakeProvider(
        clubs_by_competition={
            "PL": [_club("1", "Alpha FC", short_name="A", country="Testland")]
        }
    )
    monkeypatch.setattr(correspondance, "FootballDataProvider", lambda: owned)
    out_path = tmp_path / "defaut.csv"

    rows, _, stderr = _run(database, None, out_path)

    assert stderr == ""
    assert owned.competition_calls == [
        (code, CURRENT_SEASON) for code in COMPETITIONS
    ]
    assert owned.match_calls == [(code, SEASON) for code in COMPETITIONS]
    assert len(rows) == 1
    assert owned.aclose_calls == 1
    assert out_path.exists()


def test_default_provider_limiter_and_key(monkeypatch):
    key = "fake-default-provider-key-271828"
    monkeypatch.setenv("FOOTBALL_DATA_API_KEY", key)
    monkeypatch.delenv("API_MIN_INTERVAL", raising=False)

    provider = correspondance.FootballDataProvider()
    try:
        assert correspondance.PROVIDER_NAME == "football-data"
        assert provider.name == "football-data"
        assert provider.min_interval == 7.0
        assert provider._api_key == key
    finally:
        asyncio.run(provider.aclose())


# ---------------------------------------------------------------------------
# 7. Validation DATABASE_URL : hôte distant refusé, SQLite/localhost acceptés
# ---------------------------------------------------------------------------


def test_remote_database_host_is_refused_without_provider_call(database, tmp_path):
    provider = FakeProvider()
    out_path = tmp_path / "distant.csv"

    with pytest.raises(ImporterError) as excinfo:
        correspondance.run_correspondance(
            SEASON,
            CURRENT_SEASON,
            out_path,
            database_url=REMOTE_DATABASE_URL,
            provider=provider,
            out_stream=io.StringIO(),
            err_stream=io.StringIO(),
        )

    message = str(excinfo.value)
    assert "motdepasse" not in message
    assert REMOTE_DATABASE_URL not in message
    assert provider.competition_calls == []
    assert provider.match_calls == []
    assert provider.aclose_calls == 0
    assert not out_path.exists()


def test_missing_database_url_is_refused(database, tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    provider = FakeProvider()
    out_path = tmp_path / "absente.csv"

    with pytest.raises(ImporterError):
        correspondance.run_correspondance(
            SEASON,
            CURRENT_SEASON,
            out_path,
            database_url=None,
            provider=provider,
            out_stream=io.StringIO(),
            err_stream=io.StringIO(),
        )

    assert provider.competition_calls == []
    assert not out_path.exists()


def test_sqlite_url_is_accepted(database, tmp_path):
    provider = FakeProvider()
    out_path = tmp_path / "sqlite_ok.csv"

    rows, stdout, stderr = _run(database, provider, out_path)

    assert rows == []
    assert stderr == ""
    assert stdout == (
        "deja_lie: 0\n"
        "certain: 0\n"
        "probable: 0\n"
        "a_valider: 0\n"
        "absent_de_la_base: 0\n"
    )
    raw, header, data = _read_csv(out_path)
    assert raw.startswith(b"\xef\xbb\xbf")
    assert header == CSV_HEADER
    assert data == []
    assert provider.aclose_calls == 0


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1"])
def test_local_database_hosts_are_accepted(database, tmp_path, monkeypatch, host):
    seen: dict[str, object] = {}

    def fake_snapshot(url: str, season: int):
        seen["url"] = url
        seen["season"] = season
        return {}, {}, []

    monkeypatch.setattr(correspondance, "_load_db_snapshot", fake_snapshot)
    provider = FakeProvider()
    out_path = tmp_path / f"local_{host}.csv"
    url = f"postgresql://user:motdepasse@{host}:5432/pitchside"

    rows = correspondance.run_correspondance(
        SEASON,
        CURRENT_SEASON,
        out_path,
        database_url=url,
        provider=provider,
        out_stream=io.StringIO(),
        err_stream=io.StringIO(),
    )

    assert rows == []
    assert out_path.exists()
    assert str(seen["url"]).startswith("postgresql+psycopg://")
    assert seen["season"] == SEASON


# ---------------------------------------------------------------------------
# 8. Fichier existant jamais écrasé
# ---------------------------------------------------------------------------


def test_existing_output_file_is_not_overwritten(database, tmp_path):
    out_path = tmp_path / "existant.csv"
    sentinel = "contenu-sentinelle-à-conserver\n"
    out_path.write_text(sentinel, encoding="utf-8")
    before = out_path.read_bytes()
    provider = FakeProvider()

    with pytest.raises(CorrespondanceError):
        correspondance.run_correspondance(
            SEASON,
            CURRENT_SEASON,
            out_path,
            database_url=_sqlite_url(database),
            provider=provider,
            out_stream=io.StringIO(),
            err_stream=io.StringIO(),
        )

    assert out_path.read_bytes() == before
    assert provider.competition_calls == []
    assert provider.match_calls == []
    assert provider.aclose_calls == 0


# ---------------------------------------------------------------------------
# 9. Injection CSV, BOM UTF-8 et en-tête exact
# ---------------------------------------------------------------------------


def test_csv_injection_bom_and_exact_header(database, tmp_path):
    with _session_for(database) as session:
        _add_club(session, "=LocalClub", "Testland")

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [
                _club(
                    "1",
                    "=LocalClub",
                    short_name="+cmd",
                    country="Testland",
                    tla="@evil",
                ),
                _club(
                    "2",
                    "-Danger",
                    short_name="-short",
                    country="Nowhere",
                    tla="+tla",
                ),
                _club(
                    "3",
                    "@at",
                    short_name="ok",
                    country="Nowhere",
                    tla="-tla",
                ),
            ]
        }
    )
    out_path = tmp_path / "injection.csv"

    _, _, stderr = _run(database, provider, out_path)

    assert stderr == ""
    raw, header, data = _read_csv(out_path)
    assert raw.startswith(b"\xef\xbb\xbf")
    assert header == CSV_HEADER
    assert len(data) == 3

    # Aucune cellule ne commence (après espaces) par un déclencheur de formule.
    for row in data:
        for cell in row:
            stripped = cell.lstrip()
            if stripped:
                assert stripped[0] not in "=+-@", f"cellule non neutralisée: {cell!r}"

    rows = _by_provider_id(out_path)
    row1 = rows["1"]
    assert row1["api_name"] == "'=LocalClub"
    assert row1["api_short"] == "'+cmd"
    assert row1["api_tla"] == "'@evil"
    assert row1["confiance"] == "probable"
    assert row1["club_name"] == "'=LocalClub"
    assert row1["country"] == "Testland"

    row2 = rows["2"]
    assert row2["api_name"] == "'-Danger"
    assert row2["api_short"] == "'-short"
    assert row2["api_tla"] == "'+tla"
    assert row2["confiance"] == "absent_de_la_base"
    assert row2["club_name"] == ""

    row3 = rows["3"]
    assert row3["api_name"] == "'@at"
    assert row3["api_tla"] == "'-tla"


# ---------------------------------------------------------------------------
# 10. Normalisation accents/casse/ponctuation/sigles et pays
# ---------------------------------------------------------------------------


def test_normalization_rules():
    assert normalize_name("FC Alpha") == "alpha"
    assert normalize_name("Alpha CF") == "alpha"
    assert normalize_name("AFC Beta") == "beta"
    assert normalize_name("Beta SC") == "beta"
    assert normalize_name("AC Gamma") == "gamma"
    assert normalize_name("AS Delta") == "delta"
    assert normalize_name("Delta AS") == "delta"
    assert normalize_name("AShton") == "ashton"
    assert normalize_name("AS Étoile-Rouge, FC!") == "etoile rouge"
    assert normalize_name("Paris—Saint-Germain, CF") == "paris saint germain"
    assert normalize_name(None) == ""

    assert normalize_country("Côte d'Ivoire") == "cote d ivoire"
    assert normalize_country("  FRANCE ") == "france"
    assert normalize_country(None) == ""


def test_name_matching_uses_normalization_and_country(database, tmp_path):
    with _session_for(database) as session:
        _add_club(session, "Étoile Rouge FC", "Côte d'Ivoire")

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [
                _club("1001", "etoile rouge", country="Cote d'Ivoire"),
                _club("1002", "Etoile Rouge", country="Espagne"),
            ]
        }
    )
    out_path = tmp_path / "normalisation.csv"

    _, _, stderr = _run(database, provider, out_path)

    assert stderr == ""
    rows = _by_provider_id(out_path)

    matched = rows["1001"]
    assert matched["methode"] == "nom"
    assert matched["confiance"] == "probable"
    assert matched["club_name"] == "Étoile Rouge FC"
    assert matched["country"] == "Côte d'Ivoire"

    other_country = rows["1002"]
    assert other_country["methode"] == "aucune"
    assert other_country["confiance"] == "absent_de_la_base"
    assert other_country["club_name"] == ""
    assert other_country["country"] == "Espagne"


# ---------------------------------------------------------------------------
# 11. Conflit empreinte/nom et un-à-un avec deja_lie
# ---------------------------------------------------------------------------


def test_fingerprint_name_conflict_goes_to_a_valider(database, tmp_path):
    scores = [(1, 0), (2, 1), (3, 0), (4, 2), (2, 0)]
    with _session_for(database) as session:
        pl = _add_competition(session, "PL")
        season = _add_season(session, pl, SEASON)
        conflict = _add_club(session, "Conflict Local", "Testland")
        other = _add_club(session, "Other Local", "Testland")

        api_matches = []
        for offset, (home_score, away_score) in enumerate(scores):
            # Other Local est à domicile, Conflict Local à l'extérieur.
            _add_match(
                session,
                season,
                other,
                conflict,
                offset=offset,
                home_score=home_score,
                away_score=away_score,
            )
            # Côté API, le club 700 est à domicile : l'empreinte vote pour
            # Other Local, alors que le nom pointe vers Conflict Local.
            api_matches.append(
                _api_match(
                    700,
                    "PL",
                    offset,
                    700,
                    999,
                    home_score,
                    away_score,
                )
            )

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [_club("700", "Conflict Local", short_name="CON", tla="CON")]
        },
        matches=api_matches,
    )
    out_path = tmp_path / "conflit.csv"

    _, stdout, stderr = _run(database, provider, out_path)

    assert stderr == ""
    row = _by_provider_id(out_path)["700"]
    assert row["methode"] == "empreinte"
    assert row["confiance"] == "a_valider"
    assert row["club_name"] == ""
    assert row["country"] == "Testland"
    assert row["matchs_concordants"] == "5"
    assert row["decision"] == ""
    assert "a_valider: 1" in stdout


def test_deja_lie_wins_one_to_one_collision(database, tmp_path):
    with _session_for(database) as session:
        local = _add_club(session, "Zulu Club", "Testland")
        _add_external_id(session, local, "600")

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [
                _club("600", "Zulu API"),
                _club("601", "Zulu Club", country="Testland"),
            ]
        }
    )
    out_path = tmp_path / "deja_lie_prioritaire.csv"

    _, stdout, _ = _run(database, provider, out_path)

    rows = _by_provider_id(out_path)
    retained = rows["600"]
    assert retained["confiance"] == "deja_lie"
    assert retained["methode"] == "identifiant"
    assert retained["club_name"] == "Zulu Club"
    assert retained["country"] == "Testland"

    demoted = rows["601"]
    assert demoted["confiance"] == "a_valider"
    assert demoted["methode"] == "nom"
    assert demoted["club_name"] == ""
    assert demoted["country"] == "Testland"

    assert "deja_lie: 1" in stdout
    assert "a_valider: 1" in stdout


# ---------------------------------------------------------------------------
# 12. CLI match_clubs.main
# ---------------------------------------------------------------------------


def test_cli_requires_arguments():
    parser = match_clubs.build_parser()
    with pytest.raises(SystemExit) as excinfo:
        parser.parse_args([])
    assert excinfo.value.code == 2

    with pytest.raises(SystemExit) as excinfo:
        match_clubs.main(["--season", "2024"])
    assert excinfo.value.code == 2


def test_cli_success_returns_zero(database, tmp_path, monkeypatch):
    calls: list[tuple] = []

    def fake_run(season, current_season, out_path, **kwargs):
        calls.append((season, current_season, out_path, kwargs))
        return []

    monkeypatch.setattr(correspondance, "run_correspondance", fake_run)
    out_path = tmp_path / "cli_succes.csv"

    code = match_clubs.main(
        [
            "--season",
            "2024",
            "--current-season",
            "2025",
            "--out",
            str(out_path),
        ]
    )

    assert code == 0
    assert len(calls) == 1
    season, current_season, out, kwargs = calls[0]
    assert season == 2024
    assert current_season == 2025
    assert out == str(out_path)
    assert "out_stream" in kwargs
    assert "err_stream" in kwargs


def test_cli_error_returns_one_and_sanitizes(capsys, monkeypatch, tmp_path):
    def failing_run(*_args, **_kwargs):
        raise CorrespondanceError(
            "échec vers postgresql://user:motdepasse@db.remote.example.com:5432/pitchside"
        )

    monkeypatch.setattr(correspondance, "run_correspondance", failing_run)
    out_path = tmp_path / "cli_echec.csv"

    code = match_clubs.main(
        [
            "--season",
            "2024",
            "--current-season",
            "2025",
            "--out",
            str(out_path),
        ]
    )
    captured = capsys.readouterr()

    assert code == 1
    assert "Erreur :" in captured.err
    assert "CorrespondanceError" in captured.err
    assert "motdepasse" not in captured.err
    assert "postgresql://" not in captured.err
    assert "postgresql://user:motdepasse@db.remote.example.com:5432/pitchside" not in captured.err


# ---------------------------------------------------------------------------
# 13. Régressions empreinte : doublons locaux et clé locale ambiguë
# ---------------------------------------------------------------------------


def test_fingerprint_duplicate_local_matches_do_not_inflate_total(database, tmp_path):
    """4 matchs API distincts + 2 lignes locales par clé -> 4 concordants, pas certain."""
    scores = [(1, 0), (2, 1), (3, 0), (4, 2)]
    with _session_for(database) as session:
        pl = _add_competition(session, "PL")
        season = _add_season(session, pl, SEASON)
        local = _add_club(session, "Regression Local", "Testland")
        opponent_one = _add_club(session, "Duplicate Opp One", "Testland")
        opponent_two = _add_club(session, "Duplicate Opp Two", "Testland")

        api_matches = []
        for offset, (home_score, away_score) in enumerate(scores):
            # Deux lignes locales dupliquées pour la même clé
            # (compétition, date UTC, score, côté domicile).
            for opponent in (opponent_one, opponent_two):
                _add_match(
                    session,
                    season,
                    local,
                    opponent,
                    offset=offset,
                    home_score=home_score,
                    away_score=away_score,
                )
            api_matches.append(
                _api_match(
                    1100,
                    "PL",
                    offset,
                    1100,
                    999,
                    home_score,
                    away_score,
                )
            )

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [_club("1100", "Regression Local", country="Testland")]
        },
        matches=api_matches,
    )
    out_path = tmp_path / "doublons_locaux_4.csv"

    _, stdout, stderr = _run(database, provider, out_path)

    assert stderr == ""
    row = _by_provider_id(out_path)["1100"]
    assert row["confiance"] == "probable"
    assert row["confiance"] != "certain"
    assert row["methode"] == "nom"
    assert row["club_name"] == "Regression Local"
    assert row["matchs_concordants"] == "4"
    assert "certain: 0" in stdout
    assert "probable: 1" in stdout


def test_fingerprint_duplicate_local_matches_five_api_matches_still_certain(
    database, tmp_path
):
    """5 matchs API distincts + doublons locaux -> certain avec 5 concordants."""
    scores = [(1, 0), (2, 1), (3, 0), (4, 2), (2, 0)]
    with _session_for(database) as session:
        pl = _add_competition(session, "PL")
        season = _add_season(session, pl, SEASON)
        local = _add_club(session, "Regression Local", "Testland")
        opponent_one = _add_club(session, "Duplicate Opp One", "Testland")
        opponent_two = _add_club(session, "Duplicate Opp Two", "Testland")

        api_matches = []
        for offset, (home_score, away_score) in enumerate(scores):
            for opponent in (opponent_one, opponent_two):
                _add_match(
                    session,
                    season,
                    local,
                    opponent,
                    offset=offset,
                    home_score=home_score,
                    away_score=away_score,
                )
            api_matches.append(
                _api_match(
                    1101,
                    "PL",
                    offset,
                    1101,
                    999,
                    home_score,
                    away_score,
                )
            )

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [_club("1101", "Regression API Different", country="Testland")]
        },
        matches=api_matches,
    )
    out_path = tmp_path / "doublons_locaux_5.csv"

    _, stdout, stderr = _run(database, provider, out_path)

    assert stderr == ""
    row = _by_provider_id(out_path)["1101"]
    assert row["methode"] == "empreinte"
    assert row["confiance"] == "certain"
    assert row["club_name"] == "Regression Local"
    assert row["matchs_concordants"] == "5"
    assert "certain: 1" in stdout


def test_fingerprint_ambiguous_local_key_does_not_vote(database, tmp_path):
    """Une clé avec 2 clubs locaux différents du même côté ne compte pas."""
    valid_scores = [(1, 0), (2, 1), (3, 0), (4, 2)]
    with _session_for(database) as session:
        pl = _add_competition(session, "PL")
        season = _add_season(session, pl, SEASON)
        local = _add_club(session, "Ambiguous Local", "Testland")
        other_local = _add_club(session, "Ambiguous Other", "Testland")
        opponent_one = _add_club(session, "Sparring One", "Testland")
        opponent_two = _add_club(session, "Sparring Two", "Testland")

        api_matches = []
        for offset, (home_score, away_score) in enumerate(valid_scores):
            _add_match(
                session,
                season,
                local,
                opponent_one,
                offset=offset,
                home_score=home_score,
                away_score=away_score,
            )
            api_matches.append(
                _api_match(
                    1200,
                    "PL",
                    offset,
                    1200,
                    999,
                    home_score,
                    away_score,
                )
            )

        # Clé ambiguë : même compétition, même date UTC, même score, même côté
        # domicile, mais deux clubs locaux différents.
        ambiguous_offset = len(valid_scores)
        ambiguous_score = (3, 2)
        _add_match(
            session,
            season,
            local,
            opponent_one,
            offset=ambiguous_offset,
            home_score=ambiguous_score[0],
            away_score=ambiguous_score[1],
        )
        _add_match(
            session,
            season,
            other_local,
            opponent_two,
            offset=ambiguous_offset,
            home_score=ambiguous_score[0],
            away_score=ambiguous_score[1],
        )
        api_matches.append(
            _api_match(
                1200,
                "PL",
                ambiguous_offset,
                1200,
                999,
                ambiguous_score[0],
                ambiguous_score[1],
            )
        )

    provider = FakeProvider(
        clubs_by_competition={
            "PL": [_club("1200", "Ambiguous Local", country="Testland")]
        },
        matches=api_matches,
    )
    out_path = tmp_path / "cle_ambigue.csv"

    _, stdout, stderr = _run(database, provider, out_path)

    assert stderr == ""
    row = _by_provider_id(out_path)["1200"]
    assert row["confiance"] == "probable"
    assert row["confiance"] != "certain"
    assert row["methode"] == "nom"
    assert row["club_name"] == "Ambiguous Local"
    # 4 votes seulement : la clé ambiguë n'est ni comptée ni gonflée.
    assert row["matchs_concordants"] == "4"
    assert "certain: 0" in stdout
    assert "probable: 1" in stdout
