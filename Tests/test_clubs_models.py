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

import db  # noqa: E402

ALEMBIC_INI = ROOT / "alembic.ini"
ALEMBIC_DIR = ROOT / "alembic"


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
# 1. Création d'un club avec le seul nécessaire
# ---------------------------------------------------------------------------


def test_club_minimal_creation_defaults(database):
    with _session() as session:
        club = db.Club(provider="test", provider_id=1, name="Club Test")
        session.add(club)
        session.commit()
        session.refresh(club)

        assert club.id is not None
        assert club.provider == "test"
        assert club.provider_id == 1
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
            "crest_url",
        ):
            assert getattr(club, optional_field) is None, optional_field

        assert club.data_complete is False
        assert isinstance(club.last_updated, datetime)
        assert isinstance(club.created_at, datetime)


# ---------------------------------------------------------------------------
# 2. Unicité (provider, provider_id) des clubs
# ---------------------------------------------------------------------------


def test_club_unique_provider_provider_id(database):
    with _session() as session:
        session.add(db.Club(provider="test", provider_id=2, name="Club A"))
        session.commit()

        session.add(db.Club(provider="test", provider_id=2, name="Club B"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Le même provider_id sous un autre provider est accepté.
        other_provider = db.Club(provider="other", provider_id=2, name="Club C")
        session.add(other_provider)
        session.commit()
        assert other_provider.id is not None

        clubs = session.scalars(sa.select(db.Club)).all()
        assert {(club.provider, club.provider_id) for club in clubs} == {
            ("test", 2),
            ("other", 2),
        }


# ---------------------------------------------------------------------------
# 3. Unicité (provider, provider_id) des joueurs
# ---------------------------------------------------------------------------


def test_player_unique_provider_provider_id(database):
    with _session() as session:
        session.add(db.Player(provider="test", provider_id=10, name="Player A"))
        session.commit()

        session.add(db.Player(provider="test", provider_id=10, name="Player B"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        players = session.scalars(sa.select(db.Player)).all()
        assert len(players) == 1
        assert players[0].name == "Player A"


# ---------------------------------------------------------------------------
# 4. Unicité (club_id, competition_code) et multiplicité des compétitions
# ---------------------------------------------------------------------------


def test_club_competition_unique_and_multiplicity(database):
    with _session() as session:
        club_a = db.Club(provider="test", provider_id=11, name="Club A")
        club_b = db.Club(provider="test", provider_id=12, name="Club B")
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
# 5. PRAGMA foreign_keys actif sur une connexion du moteur SQLite
# ---------------------------------------------------------------------------


def test_sqlite_foreign_keys_pragma_enabled(database):
    engine = db.get_engine()
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


# ---------------------------------------------------------------------------
# 6. Suppression d'un club : cascade compétitions, joueurs conservés à NULL
# ---------------------------------------------------------------------------


def test_deleting_club_cascades_competitions_and_keeps_players(database):
    with _session() as session:
        club = db.Club(provider="test", provider_id=20, name="Club Delete")
        session.add(club)
        session.commit()
        club_id = club.id

        player = db.Player(
            provider="test",
            provider_id=21,
            name="Player Keep",
            club_id=club_id,
        )
        session.add_all(
            [
                db.ClubCompetition(club_id=club_id, competition_code="PL"),
                db.ClubCompetition(club_id=club_id, competition_code="CL"),
                player,
            ]
        )
        session.commit()
        player_id = player.id

        session.delete(club)
        session.commit()
        session.expire_all()

        assert session.get(db.Club, club_id) is None
        assert session.scalars(sa.select(db.ClubCompetition)).all() == []

        kept_player = session.get(db.Player, player_id)
        assert kept_player is not None
        assert kept_player.name == "Player Keep"
        assert kept_player.club_id is None
        assert len(session.scalars(sa.select(db.Player)).all()) == 1


# ---------------------------------------------------------------------------
# 7. Joueur sans club, position et date de naissance nulles
# ---------------------------------------------------------------------------


def test_player_without_club_and_null_optionals_accepted(database):
    with _session() as session:
        player = db.Player(
            provider="test",
            provider_id=30,
            name="Free Player",
            club_id=None,
            position=None,
            date_of_birth=None,
            nationality=None,
        )
        session.add(player)
        session.commit()
        session.refresh(player)

        assert player.id is not None
        assert player.club_id is None
        assert player.position is None
        assert player.date_of_birth is None
        assert player.nationality is None


# ---------------------------------------------------------------------------
# 8. last_updated change après modification d'un club
# ---------------------------------------------------------------------------


def test_club_last_updated_changes_after_update(database):
    with _session() as session:
        club = db.Club(provider="test", provider_id=40, name="Club Before")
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
# 9. Alembic : alembic check sans écart, downgrade -1 conserve users/favorites
# ---------------------------------------------------------------------------


def test_alembic_check_and_downgrade_minus_one(alembic_database):
    command, Config = _load_installed_alembic()
    cfg = _alembic_config(Config)

    engine = db.get_engine()

    def _column_snapshot(table_name: str) -> dict[str, tuple[str, bool]]:
        inspector = sa.inspect(engine)
        return {
            column["name"]: (str(column["type"]), column["nullable"])
            for column in inspector.get_columns(table_name)
        }

    inspector = sa.inspect(engine)
    assert {
        "clubs",
        "club_competitions",
        "players",
        "users",
        "user_favorites",
    } <= set(inspector.get_table_names())
    users_before = _column_snapshot("users")
    favorites_before = _column_snapshot("user_favorites")

    # Aucune différence entre les modèles et la base migrée.
    command.check(cfg)

    command.downgrade(cfg, "-1")
    engine.dispose()

    inspector_after = sa.inspect(engine)
    remaining = set(inspector_after.get_table_names())
    assert "clubs" not in remaining
    assert "club_competitions" not in remaining
    assert "players" not in remaining
    assert {"users", "user_favorites"} <= remaining
    assert _column_snapshot("users") == users_before
    assert _column_snapshot("user_favorites") == favorites_before
