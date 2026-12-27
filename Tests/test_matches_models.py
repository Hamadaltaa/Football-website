"""Tests de persistance compétitions, saisons, matchs et imports.

Les tests s'exécutent sur une base SQLite temporaire dans ``tmp_path``, sans
réseau ni donnée réelle. Chaque assertion métier est rejouée sur deux bases
créées différemment :

- ``init_db_database`` : schéma créé par ``db.init_db()`` (``create_all``) ;
- ``alembic_database`` : schéma créé par ``alembic upgrade head``.

Même méthode de configuration que ``Tests/test_clubs_models.py`` : variables
d'environnement avant l'import de ``db``, SQLite temporaire injectée par
``monkeypatch``, ``db.dispose_engine()`` avant et après chaque fixture.
Aucun test n'est ignoré : si Alembic manque, les tests qui en dépendent
échouent.
"""

from __future__ import annotations

import logging
import os
import re
import sys
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterator

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_JWT_SECRET = "pitchside-test-secret-0123456789abcdefghijklmnopqrstuvwxyz"
PROD_ORIGIN = "https://hamadaltaa.github.io"

# Configuration obligatoire AVANT l'import de db (même méthode que
# Tests/test_clubs_models.py).
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET"] = TEST_JWT_SECRET
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["CORS_ORIGINS"] = (
    f"{PROD_ORIGIN},http://localhost:5500,http://127.0.0.1:5500"
)
os.environ.pop("MIGRATION_DATABASE_URL", None)

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

import db  # noqa: E402

ALEMBIC_INI = ROOT / "alembic.ini"
ALEMBIC_DIR = ROOT / "alembic"

BASELINE_TABLES = {"users", "user_favorites"}
SCHEMA_0002_TABLES = BASELINE_TABLES | {"clubs", "club_competitions", "players"}
SCHEMA_0003_TABLES = SCHEMA_0002_TABLES | {
    "club_external_ids",
    "player_external_ids",
}
NEW_TABLES = {
    "competitions",
    "seasons",
    "matches",
    "match_team_stats",
    "match_external_ids",
    "import_runs",
}
HEAD_TABLES = SCHEMA_0003_TABLES | NEW_TABLES
HEAD_REVISION = "0004_matches"
DOWNGRADED_REVISION = "0003_clubs_flexible"

BETTING_COLUMN_PATTERN = re.compile(
    r"(?i)(bet|odds|cote|bookmaker|wager|stake|pari)"
)


def _load_installed_alembic():
    """Importe le paquet Alembic installé, pas le dossier ``alembic/`` local."""

    def is_project_root(entry: str) -> bool:
        try:
            candidate = Path(entry) if entry else Path(os.getcwd())
            return candidate.resolve() == ROOT
        except (OSError, RuntimeError):
            return False

    saved_path = list(sys.path)
    sys.path[:] = [entry for entry in sys.path if not is_project_root(entry)]
    try:
        shadow = sys.modules.get("alembic")
        if shadow is not None and getattr(shadow, "__file__", None) is None:
            del sys.modules["alembic"]
        from alembic import command
        from alembic.config import Config
    finally:
        sys.path[:] = saved_path
    return command, Config


def _alembic_config(Config):
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    return cfg


def _configure_sqlite_env(monkeypatch, database_path: Path, *, migration: bool) -> str:
    url = f"sqlite:///{database_path.as_posix()}"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("DATABASE_URL", url)
    if migration:
        monkeypatch.setenv("MIGRATION_DATABASE_URL", url)
    else:
        monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)
    return url


@contextmanager
def _session() -> Iterator[sa.orm.Session]:
    session = db.get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def _sqlite_url(database_path: Path) -> str:
    return f"sqlite:///{database_path.as_posix()}"


def _table_names(database_path: Path) -> set[str]:
    engine = sa.create_engine(_sqlite_url(database_path))
    try:
        return set(sa.inspect(engine).get_table_names())
    finally:
        engine.dispose()


def _current_revision(database_path: Path) -> str | None:
    engine = sa.create_engine(_sqlite_url(database_path))
    try:
        with engine.connect() as connection:
            return connection.execute(
                sa.text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
    finally:
        engine.dispose()


def _count_rows(database_path: Path, table_name: str) -> int:
    engine = sa.create_engine(_sqlite_url(database_path))
    try:
        with engine.connect() as connection:
            return connection.execute(
                sa.text(f"SELECT COUNT(*) FROM {table_name}")
            ).scalar_one()
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# Isolation du logging : alembic/env.py appelle logging.config.fileConfig()
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _restore_logging_state():
    """Sauvegarde/restaure le logging, car ``env.py`` appelle ``fileConfig``."""

    root = logging.getLogger()
    manager = logging.Logger.manager
    saved_disable = manager.disable
    saved_root = (root.level, list(root.handlers), root.disabled)
    saved_loggers: dict[str, tuple] = {}
    for name, logger in list(manager.loggerDict.items()):
        if isinstance(logger, logging.Logger):
            saved_loggers[name] = (
                logger.level,
                logger.disabled,
                logger.propagate,
                list(logger.handlers),
                list(logger.filters),
            )

    try:
        yield
    finally:
        manager.disable = saved_disable
        root.setLevel(saved_root[0])
        root.disabled = saved_root[2]
        root.handlers[:] = saved_root[1]
        for name, state in saved_loggers.items():
            logger = manager.loggerDict.get(name)
            if isinstance(logger, logging.Logger):
                logger.setLevel(state[0])
                logger.disabled = state[1]
                logger.propagate = state[2]
                logger.handlers[:] = state[3]
                logger.filters[:] = state[4]


# ---------------------------------------------------------------------------
# Bases temporaires : create_all() et Alembic
# ---------------------------------------------------------------------------


@pytest.fixture()
def init_db_database(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_matches_init_db.db"
    _configure_sqlite_env(monkeypatch, database_path, migration=False)

    db.dispose_engine()
    try:
        db.init_db()
        yield database_path
    finally:
        db.dispose_engine()


@pytest.fixture()
def alembic_database(tmp_path, monkeypatch, _restore_logging_state):
    # Import paresseux : les tests init_db restent exécutables sans Alembic,
    # mais un Alembic absent fait échouer cette fixture (aucun skip).
    command, Config = _load_installed_alembic()

    database_path = tmp_path / "pitchside_matches_alembic.db"
    _configure_sqlite_env(monkeypatch, database_path, migration=True)

    db.dispose_engine()
    try:
        command.upgrade(_alembic_config(Config), "head")
        yield database_path
    finally:
        db.dispose_engine()


@pytest.fixture(params=["init_db_database", "alembic_database"])
def database(request):
    """Base temporaire paramétrée : init_db() puis Alembic."""

    return request.getfixturevalue(request.param)


# ---------------------------------------------------------------------------
# Helpers de jeu de données
# ---------------------------------------------------------------------------


def _seed_competition_and_season(
    session,
    *,
    code: str = "PL",
    name: str = "Premier League",
    start_year: int = 2026,
):
    competition = db.Competition(code=code, name=name)
    session.add(competition)
    session.flush()
    season = db.Season(competition_id=competition.id, start_year=start_year)
    session.add(season)
    session.flush()
    return competition, season


def _seed_match_graph(session):
    competition, season = _seed_competition_and_season(session)
    home = db.Club(name="Home Club")
    away = db.Club(name="Away Club")
    session.add_all([home, away])
    session.flush()
    match = db.Match(
        season_id=season.id,
        home_club_id=home.id,
        away_club_id=away.id,
        match_date=date(2026, 8, 15),
        status="scheduled",
    )
    session.add(match)
    session.flush()
    return competition, season, home, away, match


def _seed_competition_season_and_clubs(session):
    competition, season = _seed_competition_and_season(session)
    home = db.Club(name="Home Club")
    away = db.Club(name="Away Club")
    session.add_all([home, away])
    session.flush()
    return competition, season, home, away


# ---------------------------------------------------------------------------
# 1. Créations minimales et défauts de chaque nouveau modèle
# ---------------------------------------------------------------------------


def test_competition_minimal_creation_defaults(database):
    with _session() as session:
        competition = db.Competition(code="PL", name="Premier League")
        session.add(competition)
        session.commit()
        session.refresh(competition)

        assert competition.id is not None
        assert competition.code == "PL"
        assert competition.name == "Premier League"
        assert competition.country is None
        assert competition.source is None
        assert isinstance(competition.extra, dict)
        assert competition.extra == {}
        assert isinstance(competition.locked_fields, list)
        assert competition.locked_fields == []
        assert isinstance(competition.created_at, datetime)
        assert isinstance(competition.last_updated, datetime)


def test_season_minimal_creation_defaults(database):
    with _session() as session:
        competition = db.Competition(code="PL", name="Premier League")
        session.add(competition)
        session.commit()

        season = db.Season(competition_id=competition.id, start_year=2026)
        session.add(season)
        session.commit()
        session.refresh(season)

        assert season.id is not None
        assert season.competition_id == competition.id
        assert season.start_year == 2026
        assert season.label is None
        assert season.source is None
        assert isinstance(season.extra, dict)
        assert season.extra == {}
        assert isinstance(season.locked_fields, list)
        assert season.locked_fields == []
        assert isinstance(season.created_at, datetime)
        assert isinstance(season.last_updated, datetime)


def test_match_minimal_creation_defaults(database):
    with _session() as session:
        _, season, home, away = _seed_competition_season_and_clubs(session)
        session.commit()

        match = db.Match(
            season_id=season.id,
            home_club_id=home.id,
            away_club_id=away.id,
            match_date=date(2026, 8, 15),
            status="scheduled",
        )
        session.add(match)
        session.commit()
        session.refresh(match)

        assert match.id is not None
        assert match.season_id == season.id
        assert match.home_club_id == home.id
        assert match.away_club_id == away.id
        assert match.match_date == date(2026, 8, 15)
        assert match.status == "scheduled"

        for optional_field in (
            "kickoff_utc",
            "home_score",
            "away_score",
            "home_ht_score",
            "away_ht_score",
            "home_penalties",
            "away_penalties",
            "matchday",
            "venue",
            "source",
        ):
            assert getattr(match, optional_field) is None, optional_field

        assert isinstance(match.extra, dict)
        assert match.extra == {}
        assert isinstance(match.locked_fields, list)
        assert match.locked_fields == []
        assert isinstance(match.created_at, datetime)
        assert isinstance(match.last_updated, datetime)


def test_match_team_stats_minimal_creation_defaults(database):
    with _session() as session:
        _, _, home, _, match = _seed_match_graph(session)
        session.commit()

        stats = db.MatchTeamStats(match_id=match.id, club_id=home.id)
        session.add(stats)
        session.commit()
        session.refresh(stats)

        assert stats.id is not None
        assert stats.match_id == match.id
        assert stats.club_id == home.id
        for optional_field in (
            "shots",
            "shots_on_target",
            "fouls",
            "corners",
            "yellow_cards",
            "red_cards",
            "source",
        ):
            assert getattr(stats, optional_field) is None, optional_field
        assert isinstance(stats.extra, dict)
        assert stats.extra == {}
        assert isinstance(stats.locked_fields, list)
        assert stats.locked_fields == []
        assert isinstance(stats.created_at, datetime)
        assert isinstance(stats.last_updated, datetime)


def test_match_external_id_minimal_creation_defaults(database):
    with _session() as session:
        _, _, _, _, match = _seed_match_graph(session)
        session.commit()

        external_id = db.MatchExternalId(
            match_id=match.id, provider="test", provider_id="match-123"
        )
        session.add(external_id)
        session.commit()
        session.refresh(external_id)

        assert external_id.id is not None
        assert external_id.match_id == match.id
        assert external_id.provider == "test"
        assert external_id.provider_id == "match-123"


def test_import_run_minimal_creation_defaults(database):
    started = datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc)
    with _session() as session:
        run = db.ImportRun(
            provider="test",
            file_name="import.csv",
            file_sha256="a" * 64,
            status="running",
            started_at=started,
        )
        session.add(run)
        session.commit()
        session.refresh(run)

        assert run.id is not None
        assert run.provider == "test"
        assert run.file_name == "import.csv"
        assert run.file_sha256 == "a" * 64
        assert run.status == "running"
        assert isinstance(run.started_at, datetime)
        assert run.finished_at is None
        assert run.rows_total == 0
        assert run.rows_accepted == 0
        assert run.rows_rejected == 0
        assert run.report is None

        # Les valeurs par défaut côté serveur s'appliquent aussi en SQL brut.
        session.execute(
            sa.text(
                "INSERT INTO import_runs "
                "(provider, file_name, file_sha256, status, started_at) "
                "VALUES ('raw', 'raw.csv', :sha, 'running', "
                "'2026-08-15 12:00:00')"
            ),
            {"sha": "b" * 64},
        )
        session.commit()
        row = session.execute(
            sa.text(
                "SELECT rows_total, rows_accepted, rows_rejected "
                "FROM import_runs WHERE provider = 'raw'"
            )
        ).one()
        assert tuple(row) == (0, 0, 0)


# ---------------------------------------------------------------------------
# 2. Contraintes d'unicité
# ---------------------------------------------------------------------------


def test_competition_code_unique(database):
    with _session() as session:
        session.add(db.Competition(code="PL", name="Premier League"))
        session.commit()

        session.add(db.Competition(code="PL", name="Duplicate League"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        other = db.Competition(code="CL", name="Champions League")
        session.add(other)
        session.commit()

        rows = session.scalars(sa.select(db.Competition)).all()
        assert {(row.code, row.name) for row in rows} == {
            ("PL", "Premier League"),
            ("CL", "Champions League"),
        }


def test_season_unique_competition_start_year(database):
    with _session() as session:
        comp1 = db.Competition(code="PL", name="Premier League")
        comp2 = db.Competition(code="L1", name="Ligue 1")
        session.add_all([comp1, comp2])
        session.commit()
        comp1_id, comp2_id = comp1.id, comp2.id

        session.add(db.Season(competition_id=comp1_id, start_year=2026))
        session.commit()

        # Même compétition + même start_year : refusé.
        session.add(db.Season(competition_id=comp1_id, start_year=2026))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Même start_year sur une autre compétition : accepté.
        session.add(db.Season(competition_id=comp2_id, start_year=2026))
        # Même compétition avec une autre année : accepté.
        session.add(db.Season(competition_id=comp1_id, start_year=2027))
        session.commit()

        rows = session.scalars(sa.select(db.Season)).all()
        assert {(row.competition_id, row.start_year) for row in rows} == {
            (comp1_id, 2026),
            (comp2_id, 2026),
            (comp1_id, 2027),
        }


def test_match_unique_season_clubs_date(database):
    with _session() as session:
        _, season, home, away, match = _seed_match_graph(session)
        session.commit()
        season_id, home_id, away_id = season.id, home.id, away.id
        match_date = match.match_date

        # Même saison, mêmes clubs, même date : refusé.
        session.add(
            db.Match(
                season_id=season_id,
                home_club_id=home_id,
                away_club_id=away_id,
                match_date=match_date,
                status="scheduled",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        rows = session.scalars(sa.select(db.Match)).all()
        assert len(rows) == 1
        assert (
            rows[0].season_id,
            rows[0].home_club_id,
            rows[0].away_club_id,
            rows[0].match_date,
        ) == (season_id, home_id, away_id, match_date)


def test_match_same_clubs_other_date_accepted(database):
    with _session() as session:
        _, season, home, away, _ = _seed_match_graph(session)
        session.commit()
        season_id, home_id, away_id = season.id, home.id, away.id
        second_date = date(2026, 8, 22)

        # Même saison et mêmes clubs, mais une autre date : accepté.
        session.add(
            db.Match(
                season_id=season_id,
                home_club_id=home_id,
                away_club_id=away_id,
                match_date=second_date,
                status="scheduled",
            )
        )
        session.commit()

        rows = session.scalars(sa.select(db.Match)).all()
        assert {
            (row.season_id, row.home_club_id, row.away_club_id, row.match_date)
            for row in rows
        } == {
            (season_id, home_id, away_id, date(2026, 8, 15)),
            (season_id, home_id, away_id, second_date),
        }


def test_match_team_stats_unique_match_club(database):
    with _session() as session:
        _, _, home, away, match = _seed_match_graph(session)
        session.commit()
        match_id, home_id, away_id = match.id, home.id, away.id

        session.add(db.MatchTeamStats(match_id=match_id, club_id=home_id))
        session.commit()

        # Même match + même club : refusé.
        session.add(db.MatchTeamStats(match_id=match_id, club_id=home_id))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Même match + autre club : accepté.
        session.add(db.MatchTeamStats(match_id=match_id, club_id=away_id))
        session.commit()

        rows = session.scalars(sa.select(db.MatchTeamStats)).all()
        assert {(row.match_id, row.club_id) for row in rows} == {
            (match_id, home_id),
            (match_id, away_id),
        }


def test_match_external_id_unique_provider_provider_id(database):
    with _session() as session:
        _, season, home, away, match1 = _seed_match_graph(session)
        session.commit()
        season_id, home_id, away_id = season.id, home.id, away.id
        match2 = db.Match(
            season_id=season_id,
            home_club_id=home_id,
            away_club_id=away_id,
            match_date=date(2026, 8, 22),
            status="scheduled",
        )
        session.add(match2)
        session.commit()
        match1_id, match2_id = match1.id, match2.id

        session.add(
            db.MatchExternalId(
                match_id=match1_id, provider="test", provider_id="42"
            )
        )
        session.commit()

        # Même (provider, provider_id) pour un autre match : refusé.
        session.add(
            db.MatchExternalId(
                match_id=match2_id, provider="test", provider_id="42"
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Même provider_id sous un autre provider : accepté.
        session.add(
            db.MatchExternalId(
                match_id=match2_id, provider="other", provider_id="42"
            )
        )
        session.commit()

        rows = session.scalars(sa.select(db.MatchExternalId)).all()
        assert {
            (row.match_id, row.provider, row.provider_id) for row in rows
        } == {
            (match1_id, "test", "42"),
            (match2_id, "other", "42"),
        }


def test_match_external_id_unique_match_id_provider(database):
    with _session() as session:
        _, season, home, away, match1 = _seed_match_graph(session)
        session.commit()
        season_id, home_id, away_id = season.id, home.id, away.id
        match2 = db.Match(
            season_id=season_id,
            home_club_id=home_id,
            away_club_id=away_id,
            match_date=date(2026, 8, 22),
            status="scheduled",
        )
        session.add(match2)
        session.commit()
        match1_id, match2_id = match1.id, match2.id

        session.add(
            db.MatchExternalId(
                match_id=match1_id,
                provider="football-data",
                provider_id="100",
            )
        )
        session.commit()

        # Même match + même provider avec un autre provider_id : refusé.
        session.add(
            db.MatchExternalId(
                match_id=match1_id,
                provider="football-data",
                provider_id="101",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Même match + autre provider : accepté.
        session.add(
            db.MatchExternalId(
                match_id=match1_id,
                provider="other-api",
                provider_id="101",
            )
        )
        # Autre match + même provider avec un provider_id distinct : accepté.
        session.add(
            db.MatchExternalId(
                match_id=match2_id,
                provider="football-data",
                provider_id="200",
            )
        )
        session.commit()

        rows = session.scalars(sa.select(db.MatchExternalId)).all()
        assert {
            (row.match_id, row.provider, row.provider_id) for row in rows
        } == {
            (match1_id, "football-data", "100"),
            (match1_id, "other-api", "101"),
            (match2_id, "football-data", "200"),
        }


# ---------------------------------------------------------------------------
# 3. Contraintes CHECK
# ---------------------------------------------------------------------------


def test_match_home_and_away_clubs_must_differ(database):
    with _session() as session:
        _, season, home, _ = _seed_competition_season_and_clubs(session)
        session.commit()

        match = db.Match(
            season_id=season.id,
            home_club_id=home.id,
            away_club_id=home.id,
            match_date=date(2026, 8, 15),
            status="scheduled",
        )
        session.add(match)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        assert session.scalars(sa.select(db.Match)).all() == []


@pytest.mark.parametrize(
    "score_column",
    [
        "home_score",
        "away_score",
        "home_ht_score",
        "away_ht_score",
        "home_penalties",
        "away_penalties",
    ],
)
def test_match_negative_score_rejected(database, score_column):
    with _session() as session:
        _, season, home, away = _seed_competition_season_and_clubs(session)
        session.commit()

        payload = {
            "season_id": season.id,
            "home_club_id": home.id,
            "away_club_id": away.id,
            "match_date": date(2026, 8, 15),
            "status": "finished",
            score_column: -1,
        }
        session.add(db.Match(**payload))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        assert session.scalars(sa.select(db.Match)).all() == []


def test_match_non_negative_scores_accepted(database):
    with _session() as session:
        _, season, home, away = _seed_competition_season_and_clubs(session)
        session.commit()

        match = db.Match(
            season_id=season.id,
            home_club_id=home.id,
            away_club_id=away.id,
            match_date=date(2026, 8, 15),
            status="finished",
            home_score=2,
            away_score=0,
            home_ht_score=0,
            away_ht_score=0,
            home_penalties=0,
            away_penalties=0,
        )
        session.add(match)
        session.commit()
        session.refresh(match)

        assert match.home_score == 2
        assert match.away_score == 0
        assert match.home_penalties == 0
        assert match.away_penalties == 0


@pytest.mark.parametrize(
    "stat_column",
    [
        "shots",
        "shots_on_target",
        "fouls",
        "corners",
        "yellow_cards",
        "red_cards",
    ],
)
def test_match_team_stats_negative_value_rejected(database, stat_column):
    with _session() as session:
        _, _, home, _, match = _seed_match_graph(session)
        session.commit()

        payload = {"match_id": match.id, "club_id": home.id, stat_column: -1}
        session.add(db.MatchTeamStats(**payload))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        assert session.scalars(sa.select(db.MatchTeamStats)).all() == []


def test_match_team_stats_non_negative_values_accepted(database):
    with _session() as session:
        _, _, home, away, match = _seed_match_graph(session)
        session.commit()

        session.add_all(
            [
                db.MatchTeamStats(
                    match_id=match.id,
                    club_id=home.id,
                    shots=0,
                    shots_on_target=0,
                    fouls=0,
                    corners=0,
                    yellow_cards=0,
                    red_cards=0,
                ),
                db.MatchTeamStats(
                    match_id=match.id,
                    club_id=away.id,
                    shots=12,
                    shots_on_target=5,
                    fouls=9,
                    corners=4,
                    yellow_cards=2,
                    red_cards=0,
                ),
            ]
        )
        session.commit()

        rows = session.scalars(sa.select(db.MatchTeamStats)).all()
        assert len(rows) == 2
        assert all(
            (row.shots or 0) >= 0
            and (row.shots_on_target or 0) >= 0
            and (row.fouls or 0) >= 0
            and (row.corners or 0) >= 0
            and (row.yellow_cards or 0) >= 0
            and (row.red_cards or 0) >= 0
            for row in rows
        )


# ---------------------------------------------------------------------------
# 4. Suppression d'un match : CASCADE sur stats et identifiants externes
# ---------------------------------------------------------------------------


def test_deleting_match_cascades_stats_and_external_ids(database):
    with _session() as session:
        competition, season, home, away, match = _seed_match_graph(session)
        session.add_all(
            [
                db.MatchTeamStats(match_id=match.id, club_id=home.id, shots=5),
                db.MatchTeamStats(match_id=match.id, club_id=away.id, shots=3),
                db.MatchExternalId(
                    match_id=match.id,
                    provider="football-data",
                    provider_id="100",
                ),
                db.MatchExternalId(
                    match_id=match.id, provider="other-api", provider_id="200"
                ),
            ]
        )
        session.commit()
        match_id = match.id
        season_id = season.id
        competition_id = competition.id
        home_id, away_id = home.id, away.id

        session.delete(match)
        session.commit()
        session.expire_all()

        assert session.get(db.Match, match_id) is None
        assert session.scalars(sa.select(db.MatchTeamStats)).all() == []
        assert session.scalars(sa.select(db.MatchExternalId)).all() == []

        # Les parents du match sont conservés.
        assert session.get(db.Season, season_id) is not None
        assert session.get(db.Competition, competition_id) is not None
        assert session.get(db.Club, home_id) is not None
        assert session.get(db.Club, away_id) is not None


# ---------------------------------------------------------------------------
# 5. Suppressions bloquées par les FK RESTRICT
# ---------------------------------------------------------------------------


def test_deleting_competition_with_season_is_restricted(database):
    with _session() as session:
        competition = db.Competition(code="PL", name="Premier League")
        session.add(competition)
        session.commit()
        competition_id = competition.id
        season = db.Season(competition_id=competition_id, start_year=2026)
        session.add(season)
        session.commit()
        season_id = season.id

        session.delete(session.get(db.Competition, competition_id))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        assert session.get(db.Competition, competition_id) is not None
        assert session.get(db.Season, season_id) is not None


def test_deleting_season_with_match_is_restricted(database):
    with _session() as session:
        _, season, _, _, match = _seed_match_graph(session)
        session.commit()
        season_id, match_id = season.id, match.id

        session.delete(session.get(db.Season, season_id))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        assert session.get(db.Season, season_id) is not None
        assert session.get(db.Match, match_id) is not None


def test_deleting_club_referenced_by_match_is_restricted(database):
    with _session() as session:
        _, _, home, away, match = _seed_match_graph(session)
        session.commit()
        home_id, away_id, match_id = home.id, away.id, match.id

        # Club référencé comme home_club_id.
        session.delete(session.get(db.Club, home_id))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
        assert session.get(db.Club, home_id) is not None
        assert session.get(db.Match, match_id) is not None

        # Club référencé comme away_club_id.
        session.delete(session.get(db.Club, away_id))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
        assert session.get(db.Club, away_id) is not None
        assert session.get(db.Match, match_id) is not None


def test_deleting_club_referenced_by_match_team_stats_is_restricted(database):
    with _session() as session:
        _, _, home, away, match = _seed_match_graph(session)
        stats_club = db.Club(name="Stats Only Club")
        session.add(stats_club)
        session.commit()
        stats_club_id, match_id, home_id = stats_club.id, match.id, home.id

        stats = db.MatchTeamStats(match_id=match_id, club_id=stats_club_id)
        session.add(stats)
        session.commit()
        stats_id = stats.id

        # Ce club n'apparaît dans aucun match, uniquement dans les stats.
        session.delete(session.get(db.Club, stats_club_id))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        assert session.get(db.Club, stats_club_id) is not None
        assert session.get(db.MatchTeamStats, stats_id) is not None

        # Sensibilité du test : sans la ligne de stats, la suppression réussit.
        session.delete(session.get(db.MatchTeamStats, stats_id))
        session.commit()
        session.delete(session.get(db.Club, stats_club_id))
        session.commit()
        assert session.get(db.Club, stats_club_id) is None
        assert session.get(db.Match, match_id) is not None
        assert session.get(db.Club, home_id) is not None
        assert session.get(db.Club, away.id) is not None


# ---------------------------------------------------------------------------
# 6. Aucune table/colonne liée aux paris
# ---------------------------------------------------------------------------


def test_no_betting_columns_or_tables(database):
    inspector = sa.inspect(db.get_engine())
    tables = set(inspector.get_table_names()) - {"alembic_version"}
    assert tables == HEAD_TABLES

    for table_name in tables:
        assert BETTING_COLUMN_PATTERN.search(table_name) is None, table_name
        for column in inspector.get_columns(table_name):
            assert BETTING_COLUMN_PATTERN.search(column["name"]) is None, (
                f"{table_name}.{column['name']} : colonne de paris interdite"
            )


# ---------------------------------------------------------------------------
# 7. Alembic : downgrade -1 refusé avec données, accepté si vide
# ---------------------------------------------------------------------------


def test_alembic_downgrade_minus_one_refused_with_data(alembic_database):
    with _session() as session:
        _, _, home, away, match = _seed_match_graph(session)
        session.add_all(
            [
                db.MatchTeamStats(match_id=match.id, club_id=home.id, shots=1),
                db.MatchTeamStats(match_id=match.id, club_id=away.id, shots=2),
                db.MatchExternalId(
                    match_id=match.id,
                    provider="football-data",
                    provider_id="100",
                ),
                db.ImportRun(
                    provider="football-data",
                    file_name="import.csv",
                    file_sha256="a" * 64,
                    status="completed",
                    started_at=datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc),
                ),
            ]
        )
        session.commit()

    command, Config = _load_installed_alembic()
    cfg = _alembic_config(Config)

    with pytest.raises(RuntimeError):
        command.downgrade(cfg, "-1")

    assert _current_revision(alembic_database) == HEAD_REVISION
    assert _table_names(alembic_database) - {"alembic_version"} == HEAD_TABLES
    expected_counts = {
        "competitions": 1,
        "seasons": 1,
        "matches": 1,
        "match_team_stats": 2,
        "match_external_ids": 1,
        "import_runs": 1,
    }
    assert set(expected_counts) == NEW_TABLES
    for table_name, expected in expected_counts.items():
        assert _count_rows(alembic_database, table_name) == expected, table_name


def test_alembic_downgrade_minus_one_accepted_when_empty(alembic_database):
    command, Config = _load_installed_alembic()
    cfg = _alembic_config(Config)

    command.downgrade(cfg, "-1")
    db.dispose_engine()

    assert _current_revision(alembic_database) == DOWNGRADED_REVISION
    remaining = _table_names(alembic_database)
    assert remaining - {"alembic_version"} == SCHEMA_0003_TABLES
    for table_name in NEW_TABLES:
        assert table_name not in remaining
