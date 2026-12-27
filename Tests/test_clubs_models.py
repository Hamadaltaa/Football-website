"""Tests de persistance des clubs, compétitions de clubs et joueurs.

Les tests s'exécutent sur une base SQLite temporaire dans ``tmp_path``, sans
réseau ni donnée réelle : uniquement des valeurs neutres. Chaque assertion
métier est rejouée sur deux bases créées différemment :

- ``init_db_database`` : schéma créé par ``db.init_db()`` (``create_all``) ;
- ``alembic_database`` : schéma créé par ``alembic upgrade head``.

La méthode de configuration de l'environnement reprend celle de
``Tests/test_favorites.py`` (variables avant l'import de ``db``, SQLite
temporaire injectée par ``monkeypatch``, ``db.dispose_engine()`` avant et
après chaque fixture). Aucun test n'est ignoré : si Alembic manque, les tests
qui en dépendent échouent.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_JWT_SECRET = "pitchside-test-secret-0123456789abcdefghijklmnopqrstuvwxyz"
PROD_ORIGIN = "https://hamadaltaa.github.io"

# Configuration obligatoire AVANT l'import de db (même méthode que
# Tests/test_favorites.py).
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET"] = TEST_JWT_SECRET
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["CORS_ORIGINS"] = (
    f"{PROD_ORIGIN},http://localhost:5500,http://127.0.0.1:5500"
)
os.environ.pop("MIGRATION_DATABASE_URL", None)

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402
from sqlalchemy.orm.attributes import flag_modified  # noqa: E402

import db  # noqa: E402

ALEMBIC_INI = ROOT / "alembic.ini"
ALEMBIC_DIR = ROOT / "alembic"

BASELINE_TABLES = {"users", "user_favorites"}
SCHEMA_0002_TABLES = BASELINE_TABLES | {"clubs", "club_competitions", "players"}
SCHEMA_0003_TABLES = SCHEMA_0002_TABLES | {
    "club_external_ids",
    "player_external_ids",
}
MATCHES_TABLES = {
    "competitions",
    "seasons",
    "matches",
    "match_team_stats",
    "match_external_ids",
    "import_runs",
}
HEAD_TABLES = SCHEMA_0003_TABLES | MATCHES_TABLES
HEAD_REVISION = "0004_matches"
DOWNGRADED_REVISION = "0003_clubs_flexible"


def _load_installed_alembic():
    """Importe le paquet Alembic installé, pas le dossier ``alembic/`` local.

    Le dépôt contient un répertoire ``alembic/`` sans ``__init__.py``. Quand le
    paquet installé est absent, Python le traite comme un *namespace package*
    (message trompeur « cannot import name 'command' from 'alembic' »). On
    retire temporairement la racine du projet de ``sys.path`` pour importer le
    vrai paquet (ou obtenir un ``ModuleNotFoundError`` explicite), puis on la
    restaure pour que ``alembic/env.py`` puisse importer ``db``.
    """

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
    # Chemin absolu : indépendant du répertoire courant de pytest.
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
    database_path = tmp_path / "pitchside_clubs_init_db.db"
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

    database_path = tmp_path / "pitchside_clubs_alembic.db"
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
# 1. Création minimale d'un club : défauts et absence des anciens champs
# ---------------------------------------------------------------------------


def test_club_minimal_creation_defaults(database):
    with _session() as session:
        club = db.Club(name="Club Test")
        session.add(club)
        session.commit()
        session.refresh(club)

        assert club.id is not None
        assert club.name == "Club Test"

        for optional_field in (
            "short_name",
            "country",
            "founded",
            "address",
            "stadium",
            "website",
            "coach",
            "coach_nationality",
            "tla",
            "colors",
            "source",
            "fetched_at",
        ):
            assert getattr(club, optional_field) is None, optional_field

        assert isinstance(club.extra, dict)
        assert club.extra == {}
        assert isinstance(club.locked_fields, list)
        assert club.locked_fields == []
        assert club.data_complete is False
        assert isinstance(club.last_updated, datetime)
        assert isinstance(club.created_at, datetime)

        # Les anciens champs n'existent plus.
        for removed in ("provider", "provider_id", "crest_url"):
            assert not hasattr(club, removed), removed
            assert removed not in {
                column.name for column in db.Club.__table__.columns
            }


# ---------------------------------------------------------------------------
# 2. Création minimale d'un joueur : défauts et absence des anciens champs
# ---------------------------------------------------------------------------


def test_player_minimal_creation_defaults(database):
    with _session() as session:
        player = db.Player(name="Player Test")
        session.add(player)
        session.commit()
        session.refresh(player)

        assert player.id is not None
        assert player.name == "Player Test"

        for optional_field in (
            "club_id",
            "position",
            "date_of_birth",
            "nationality",
            "shirt_number",
            "source",
            "fetched_at",
        ):
            assert getattr(player, optional_field) is None, optional_field

        assert isinstance(player.extra, dict)
        assert player.extra == {}
        assert isinstance(player.locked_fields, list)
        assert player.locked_fields == []
        assert isinstance(player.created_at, datetime)
        assert isinstance(player.last_updated, datetime)

        for removed in ("provider", "provider_id", "crest_url"):
            assert not hasattr(player, removed), removed
            assert removed not in {
                column.name for column in db.Player.__table__.columns
            }


# ---------------------------------------------------------------------------
# 3. crest_url absente de toutes les tables et de tous les modèles ;
#    provider/provider_id absents de clubs et players
# ---------------------------------------------------------------------------


def test_crest_url_absent_from_all_tables_and_models(database):
    inspector = sa.inspect(db.get_engine())
    table_names = inspector.get_table_names()
    assert set(table_names) - {"alembic_version"} == HEAD_TABLES

    for table_name in table_names:
        columns = {
            column["name"] for column in inspector.get_columns(table_name)
        }
        assert "crest_url" not in columns, table_name

    models = (
        db.User,
        db.UserFavorite,
        db.Club,
        db.ClubCompetition,
        db.Player,
        db.ClubExternalId,
        db.PlayerExternalId,
        db.Competition,
        db.Season,
        db.Match,
        db.MatchTeamStats,
        db.MatchExternalId,
        db.ImportRun,
    )
    for model in models:
        column_names = {column.name for column in model.__table__.columns}
        assert "crest_url" not in column_names, model.__name__
        assert not hasattr(model, "crest_url"), model.__name__

    for model in (db.Club, db.Player):
        column_names = {column.name for column in model.__table__.columns}
        assert "provider" not in column_names, model.__name__
        assert "provider_id" not in column_names, model.__name__
        assert not hasattr(model, "provider"), model.__name__
        assert not hasattr(model, "provider_id"), model.__name__

    for model in (db.ClubExternalId, db.PlayerExternalId):
        column_names = {column.name for column in model.__table__.columns}
        assert {"provider", "provider_id"} <= column_names, model.__name__


# ---------------------------------------------------------------------------
# 4. Défauts dict/list non partagés entre deux lignes
# ---------------------------------------------------------------------------


def test_club_default_dict_and_list_not_shared(database):
    with _session() as session:
        club1 = db.Club(name="Club One")
        club2 = db.Club(name="Club Two")
        session.add_all([club1, club2])
        session.commit()
        session.refresh(club1)
        session.refresh(club2)

        assert club1.extra is not club2.extra
        assert club1.locked_fields is not club2.locked_fields
        assert club1.extra == {} and club2.extra == {}
        assert club1.locked_fields == [] and club2.locked_fields == []

        club1_id, club2_id = club1.id, club2.id
        club1.extra["origin"] = "manual"
        club1.locked_fields.append("name")
        flag_modified(club1, "extra")
        flag_modified(club1, "locked_fields")
        session.commit()
        session.expire_all()

        reloaded1 = session.get(db.Club, club1_id)
        reloaded2 = session.get(db.Club, club2_id)
        assert reloaded1.extra == {"origin": "manual"}
        assert reloaded1.locked_fields == ["name"]
        assert reloaded2.extra == {}
        assert reloaded2.locked_fields == []
        assert reloaded1.extra is not reloaded2.extra
        assert reloaded1.locked_fields is not reloaded2.locked_fields


def test_player_default_dict_and_list_not_shared(database):
    with _session() as session:
        player1 = db.Player(name="Player One")
        player2 = db.Player(name="Player Two")
        session.add_all([player1, player2])
        session.commit()
        session.refresh(player1)
        session.refresh(player2)

        assert player1.extra is not player2.extra
        assert player1.locked_fields is not player2.locked_fields
        assert player1.extra == {} and player2.extra == {}
        assert player1.locked_fields == [] and player2.locked_fields == []

        player1_id, player2_id = player1.id, player2.id
        player1.extra["source_note"] = "custom"
        player1.locked_fields.append("nationality")
        flag_modified(player1, "extra")
        flag_modified(player1, "locked_fields")
        session.commit()
        session.expire_all()

        reloaded1 = session.get(db.Player, player1_id)
        reloaded2 = session.get(db.Player, player2_id)
        assert reloaded1.extra == {"source_note": "custom"}
        assert reloaded1.locked_fields == ["nationality"]
        assert reloaded2.extra == {}
        assert reloaded2.locked_fields == []
        assert reloaded1.extra is not reloaded2.extra
        assert reloaded1.locked_fields is not reloaded2.locked_fields


# ---------------------------------------------------------------------------
# 5. Champs optionnels tla, colors, shirt_number acceptent NULL
# ---------------------------------------------------------------------------


def test_optional_tla_colors_shirt_number_accept_null(database):
    inspector = sa.inspect(db.get_engine())
    clubs_columns = {
        column["name"]: column for column in inspector.get_columns("clubs")
    }
    assert clubs_columns["tla"]["nullable"] is True
    assert clubs_columns["colors"]["nullable"] is True
    players_columns = {
        column["name"]: column for column in inspector.get_columns("players")
    }
    assert players_columns["shirt_number"]["nullable"] is True

    with _session() as session:
        explicit_club = db.Club(name="Club Explicit Null", tla=None, colors=None)
        implicit_club = db.Club(name="Club Implicit Null")
        explicit_player = db.Player(name="Player Explicit Null", shirt_number=None)
        implicit_player = db.Player(name="Player Implicit Null")
        session.add_all(
            [explicit_club, implicit_club, explicit_player, implicit_player]
        )
        session.commit()
        for row in (explicit_club, implicit_club, explicit_player, implicit_player):
            session.refresh(row)

        assert explicit_club.tla is None
        assert explicit_club.colors is None
        assert implicit_club.tla is None
        assert implicit_club.colors is None
        assert explicit_player.shirt_number is None
        assert implicit_player.shirt_number is None


# ---------------------------------------------------------------------------
# 6. Identifiants externes des clubs : unicité (provider, provider_id)
# ---------------------------------------------------------------------------


def test_club_external_id_unique_provider_provider_id(database):
    with _session() as session:
        club_a = db.Club(name="Club A")
        club_b = db.Club(name="Club B")
        session.add_all([club_a, club_b])
        session.commit()

        session.add(
            db.ClubExternalId(
                club_id=club_a.id, provider="test", provider_id="2"
            )
        )
        session.commit()

        session.add(
            db.ClubExternalId(
                club_id=club_b.id, provider="test", provider_id="2"
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Le même provider_id sous un autre provider est accepté.
        other_provider = db.ClubExternalId(
            club_id=club_b.id, provider="other", provider_id="2"
        )
        session.add(other_provider)
        session.commit()
        assert other_provider.id is not None

        rows = session.scalars(sa.select(db.ClubExternalId)).all()
        assert {
            (row.club_id, row.provider, row.provider_id) for row in rows
        } == {
            (club_a.id, "test", "2"),
            (club_b.id, "other", "2"),
        }


# ---------------------------------------------------------------------------
# 7. Identifiants externes des clubs : unicité (club_id, provider)
# ---------------------------------------------------------------------------


def test_club_external_id_unique_club_id_provider(database):
    with _session() as session:
        club_a = db.Club(name="Club A")
        club_b = db.Club(name="Club B")
        session.add_all([club_a, club_b])
        session.commit()

        session.add(
            db.ClubExternalId(
                club_id=club_a.id,
                provider="football-data",
                provider_id="10",
            )
        )
        session.commit()

        # Un même club ne peut pas avoir deux provider_ids pour le même provider.
        session.add(
            db.ClubExternalId(
                club_id=club_a.id,
                provider="football-data",
                provider_id="11",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Un club peut avoir plusieurs providers.
        session.add(
            db.ClubExternalId(
                club_id=club_a.id, provider="other-api", provider_id="11"
            )
        )
        session.commit()

        # Un même (provider, provider_id) reste interdit globalement.
        session.add(
            db.ClubExternalId(
                club_id=club_b.id,
                provider="football-data",
                provider_id="10",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Deux clubs peuvent partager le même provider avec des ids distincts.
        session.add(
            db.ClubExternalId(
                club_id=club_b.id,
                provider="football-data",
                provider_id="20",
            )
        )
        session.commit()

        rows = session.scalars(sa.select(db.ClubExternalId)).all()
        assert {
            (row.club_id, row.provider, row.provider_id) for row in rows
        } == {
            (club_a.id, "football-data", "10"),
            (club_a.id, "other-api", "11"),
            (club_b.id, "football-data", "20"),
        }


# ---------------------------------------------------------------------------
# 8. Identifiants externes des joueurs : unicité (provider, provider_id)
# ---------------------------------------------------------------------------


def test_player_external_id_unique_provider_provider_id(database):
    with _session() as session:
        player_a = db.Player(name="Player A")
        player_b = db.Player(name="Player B")
        session.add_all([player_a, player_b])
        session.commit()

        session.add(
            db.PlayerExternalId(
                player_id=player_a.id, provider="test", provider_id="10"
            )
        )
        session.commit()

        session.add(
            db.PlayerExternalId(
                player_id=player_b.id, provider="test", provider_id="10"
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        other_provider = db.PlayerExternalId(
            player_id=player_b.id, provider="other", provider_id="10"
        )
        session.add(other_provider)
        session.commit()
        assert other_provider.id is not None

        rows = session.scalars(sa.select(db.PlayerExternalId)).all()
        assert {
            (row.player_id, row.provider, row.provider_id) for row in rows
        } == {
            (player_a.id, "test", "10"),
            (player_b.id, "other", "10"),
        }


# ---------------------------------------------------------------------------
# 9. Identifiants externes des joueurs : unicité (player_id, provider)
# ---------------------------------------------------------------------------


def test_player_external_id_unique_player_id_provider(database):
    with _session() as session:
        player_a = db.Player(name="Player A")
        player_b = db.Player(name="Player B")
        session.add_all([player_a, player_b])
        session.commit()

        session.add(
            db.PlayerExternalId(
                player_id=player_a.id,
                provider="football-data",
                provider_id="50",
            )
        )
        session.commit()

        # Un même joueur ne peut pas avoir deux provider_ids pour un provider.
        session.add(
            db.PlayerExternalId(
                player_id=player_a.id,
                provider="football-data",
                provider_id="51",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Un joueur peut avoir plusieurs providers.
        session.add(
            db.PlayerExternalId(
                player_id=player_a.id, provider="other-api", provider_id="51"
            )
        )
        session.commit()

        # Un même (provider, provider_id) reste interdit globalement.
        session.add(
            db.PlayerExternalId(
                player_id=player_b.id,
                provider="football-data",
                provider_id="50",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Deux joueurs peuvent partager le même provider avec des ids distincts.
        session.add(
            db.PlayerExternalId(
                player_id=player_b.id,
                provider="football-data",
                provider_id="60",
            )
        )
        session.commit()

        rows = session.scalars(sa.select(db.PlayerExternalId)).all()
        assert {
            (row.player_id, row.provider, row.provider_id) for row in rows
        } == {
            (player_a.id, "football-data", "50"),
            (player_a.id, "other-api", "51"),
            (player_b.id, "football-data", "60"),
        }


# ---------------------------------------------------------------------------
# 10. Unicité (club_id, competition_code) et multiplicité des compétitions
# ---------------------------------------------------------------------------


def test_club_competition_unique_and_multiplicity(database):
    with _session() as session:
        club_a = db.Club(name="Club A")
        club_b = db.Club(name="Club B")
        session.add_all([club_a, club_b])
        session.commit()

        session.add(
            db.ClubCompetition(club_id=club_a.id, competition_code="PL")
        )
        session.commit()

        session.add(
            db.ClubCompetition(club_id=club_a.id, competition_code="PL")
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Un club peut avoir plusieurs compétitions ; une compétition peut
        # avoir plusieurs clubs.
        session.add_all(
            [
                db.ClubCompetition(club_id=club_a.id, competition_code="CL"),
                db.ClubCompetition(club_id=club_b.id, competition_code="PL"),
            ]
        )
        session.commit()

        rows = session.scalars(sa.select(db.ClubCompetition)).all()
        assert {(row.club_id, row.competition_code) for row in rows} == {
            (club_a.id, "PL"),
            (club_a.id, "CL"),
            (club_b.id, "PL"),
        }


# ---------------------------------------------------------------------------
# 11. PRAGMA foreign_keys actif sur une connexion du moteur SQLite
# ---------------------------------------------------------------------------


def test_sqlite_foreign_keys_pragma_enabled(database):
    engine = db.get_engine()
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


# ---------------------------------------------------------------------------
# 12. Suppression d'un club : cascade compétitions + identifiants externes,
#     joueurs conservés avec club_id NULL (et leurs identifiants externes)
# ---------------------------------------------------------------------------


def test_deleting_club_cascades_competitions_external_ids_and_keeps_players(
    database,
):
    with _session() as session:
        club = db.Club(name="Club Delete")
        session.add(club)
        session.commit()
        club_id = club.id

        player = db.Player(name="Player Keep", club_id=club_id)
        session.add(player)
        session.commit()
        player_id = player.id

        session.add_all(
            [
                db.ClubCompetition(club_id=club_id, competition_code="PL"),
                db.ClubCompetition(club_id=club_id, competition_code="CL"),
                db.ClubExternalId(
                    club_id=club_id,
                    provider="football-data",
                    provider_id="20",
                ),
                db.ClubExternalId(
                    club_id=club_id, provider="other-api", provider_id="200"
                ),
                db.PlayerExternalId(
                    player_id=player_id,
                    provider="football-data",
                    provider_id="21",
                ),
            ]
        )
        session.commit()

        session.delete(club)
        session.commit()
        session.expire_all()

        assert session.get(db.Club, club_id) is None
        assert session.scalars(sa.select(db.ClubCompetition)).all() == []
        assert session.scalars(sa.select(db.ClubExternalId)).all() == []

        kept_player = session.get(db.Player, player_id)
        assert kept_player is not None
        assert kept_player.name == "Player Keep"
        assert kept_player.club_id is None
        assert len(session.scalars(sa.select(db.Player)).all()) == 1

        # Les identifiants externes du joueur conservé ne sont pas supprimés.
        player_external_ids = session.scalars(
            sa.select(db.PlayerExternalId)
        ).all()
        assert len(player_external_ids) == 1
        assert player_external_ids[0].player_id == player_id
        assert player_external_ids[0].provider_id == "21"


# ---------------------------------------------------------------------------
# 13. Suppression d'un joueur : cascade de ses identifiants externes
# ---------------------------------------------------------------------------


def test_deleting_player_cascades_player_external_ids(database):
    with _session() as session:
        player = db.Player(name="Player Delete")
        session.add(player)
        session.commit()
        player_id = player.id

        session.add_all(
            [
                db.PlayerExternalId(
                    player_id=player_id,
                    provider="football-data",
                    provider_id="50",
                ),
                db.PlayerExternalId(
                    player_id=player_id, provider="other-api", provider_id="500"
                ),
            ]
        )
        session.commit()

        session.delete(player)
        session.commit()
        session.expire_all()

        assert session.get(db.Player, player_id) is None
        assert session.scalars(sa.select(db.PlayerExternalId)).all() == []


# ---------------------------------------------------------------------------
# 14. Joueur sans club, position et date de naissance nulles
# ---------------------------------------------------------------------------


def test_player_without_club_and_null_optionals_accepted(database):
    with _session() as session:
        player = db.Player(
            name="Free Player",
            club_id=None,
            position=None,
            date_of_birth=None,
            nationality=None,
            shirt_number=None,
        )
        session.add(player)
        session.commit()
        session.refresh(player)

        assert player.id is not None
        assert player.club_id is None
        assert player.position is None
        assert player.date_of_birth is None
        assert player.nationality is None
        assert player.shirt_number is None


# ---------------------------------------------------------------------------
# 15. last_updated change après modification d'un club
# ---------------------------------------------------------------------------


def test_club_last_updated_changes_after_update(database):
    with _session() as session:
        club = db.Club(name="Club Before")
        session.add(club)
        session.commit()
        session.refresh(club)

        before = club.last_updated
        assert isinstance(before, datetime)

        time.sleep(0.02)
        club.name = "Club After"
        session.commit()
        session.refresh(club)

        assert club.name == "Club After"
        assert isinstance(club.last_updated, datetime)
        assert club.last_updated > before


# ---------------------------------------------------------------------------
# 16. Alembic : check propre après head, downgrade -1 restaure le schéma 0003
# ---------------------------------------------------------------------------


def test_alembic_check_and_downgrade_minus_one(alembic_database):
    command, Config = _load_installed_alembic()
    cfg = _alembic_config(Config)

    def _column_snapshot(engine, table_name: str) -> dict[str, tuple[str, bool]]:
        inspector = sa.inspect(engine)
        return {
            column["name"]: (str(column["type"]), column["nullable"])
            for column in inspector.get_columns(table_name)
        }

    engine = db.get_engine()
    inspector = sa.inspect(engine)
    tables_at_head = set(inspector.get_table_names())
    # Après head : les 13 tables métier sont présentes.
    assert tables_at_head - {"alembic_version"} == HEAD_TABLES
    assert {"clubs", "club_competitions", "players", "users", "user_favorites"} <= (
        tables_at_head
    )
    assert {"club_external_ids", "player_external_ids"} <= tables_at_head
    assert MATCHES_TABLES <= tables_at_head
    users_before = _column_snapshot(engine, "users")
    favorites_before = _column_snapshot(engine, "user_favorites")

    # Aucune différence entre les modèles et la base migrée en tête.
    command.check(cfg)

    command.downgrade(cfg, "-1")
    db.dispose_engine()
    engine_after = db.get_engine()
    inspector_after = sa.inspect(engine_after)
    remaining = set(inspector_after.get_table_names())
    assert remaining - {"alembic_version"} == SCHEMA_0003_TABLES

    # Les 6 tables de 0004 disparaissent après downgrade -1.
    for table in MATCHES_TABLES:
        assert table not in remaining

    # Les tables de 0001/0002/0003 subsistent, avec le schéma 0003 flexible
    # (pas le schéma 0002).
    assert {
        "clubs",
        "club_competitions",
        "players",
        "users",
        "user_favorites",
        "club_external_ids",
        "player_external_ids",
    } <= remaining
    assert _column_snapshot(engine_after, "users") == users_before
    assert _column_snapshot(engine_after, "user_favorites") == favorites_before

    clubs_columns = {
        column["name"] for column in inspector_after.get_columns("clubs")
    }
    assert {"provider", "provider_id", "crest_url"}.isdisjoint(clubs_columns)
    assert {
        "tla",
        "colors",
        "extra",
        "locked_fields",
        "source",
        "fetched_at",
    } <= clubs_columns

    players_columns = {
        column["name"] for column in inspector_after.get_columns("players")
    }
    assert {"provider", "provider_id"}.isdisjoint(players_columns)
    assert {
        "shirt_number",
        "extra",
        "locked_fields",
        "source",
        "fetched_at",
        "created_at",
    } <= players_columns

    with engine_after.connect() as connection:
        revision = connection.execute(
            sa.text("SELECT version_num FROM alembic_version")
        ).scalar_one_or_none()
    assert revision == DOWNGRADED_REVISION
