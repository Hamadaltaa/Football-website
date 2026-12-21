"""Tests des migrations Alembic de Pitchside (sans réseau, sans ``dev.db``).

Les tests exercent l'API Python d'Alembic (``alembic.command``) sur des bases
SQLite temporaires créées dans ``tmp_path``. Ils ne démarrent jamais l'API,
n'appellent aucun fournisseur externe et ne touchent jamais ``dev.db`` ni un
fichier versionné du dépôt.

L'URL de migration est toujours injectée via ``MIGRATION_DATABASE_URL``
(prioritaire) et l'environnement ambiant est nettoyé par ``monkeypatch``.
``alembic/env.py`` appelle ``logging.config.fileConfig`` à chaque commande :
un fixture autouse sauvegarde puis restaure l'état du logging pour ne pas
perturber les autres modules de tests, quel que soit l'ordre d'exécution.
"""

from __future__ import annotations

import logging
import logging.config
import os
import re
import sys
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy import create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[1]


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
        from alembic.script import ScriptDirectory
    finally:
        sys.path[:] = saved_path
    return command, Config, ScriptDirectory


# Aucun skip : si Alembic manque, l'import échoue (ModuleNotFoundError).
command, Config, ScriptDirectory = _load_installed_alembic()

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import db  # noqa: E402

ALEMBIC_INI = ROOT / "alembic.ini"
ALEMBIC_DIR = ROOT / "alembic"
BASELINE_REVISION = "0001_baseline"
CLUBS_PLAYERS_REVISION = "0002_clubs_players"
FLEXIBLE_REVISION = "0003_clubs_flexible"
BASELINE_TABLES = ("users", "user_favorites")
CLUBS_PLAYERS_TABLES = ("clubs", "club_competitions", "players")
EXTERNAL_ID_TABLES = ("club_external_ids", "player_external_ids")
SCHEMA_0002_TABLES = BASELINE_TABLES + CLUBS_PLAYERS_TABLES
BUSINESS_TABLES = SCHEMA_0002_TABLES + EXTERNAL_ID_TABLES


# ---------------------------------------------------------------------------
# Isolation de l'environnement et du logging
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _restore_logging_state():
    """Sauvegarde/restaure le logging, car ``env.py`` appelle ``fileConfig``.

    ``fileConfig`` (appelé par ``alembic/env.py``) remplace les handlers de la
    racine et désactive les loggers existants. Sans restauration, les tests
    suivants (caplog, assertions de logs) pourraient être impactés.
    """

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


@pytest.fixture()
def clean_db_env(monkeypatch):
    """Neutralise les variables d'environnement liées à la base de données."""

    for name in ("DATABASE_URL", "MIGRATION_DATABASE_URL", "APP_ENV"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sqlite_url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def _configure_migration_env(monkeypatch, database_path: Path) -> str:
    url = _sqlite_url(database_path)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("MIGRATION_DATABASE_URL", url)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    return url


def _alembic_config() -> Config:
    cfg = Config(str(ALEMBIC_INI))
    # Chemin absolu : indépendant du répertoire courant de pytest.
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    return cfg


def _alembic_head(cfg: Config) -> str:
    """Révision de tête lue dynamiquement depuis le script Alembic."""

    head = ScriptDirectory.from_config(cfg).get_current_head()
    assert head is not None
    return head


def _table_names(database_path: Path) -> set[str]:
    engine = create_engine(_sqlite_url(database_path))
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def _current_revision(database_path: Path) -> str | None:
    engine = create_engine(_sqlite_url(database_path))
    try:
        with engine.connect() as connection:
            return connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
    finally:
        engine.dispose()


def _fk_ondelete(fk: dict) -> str | None:
    """Extrait la clause ON DELETE d'une FK reflétée par SQLite."""

    options = fk.get("options") or {}
    value = options.get("ondelete")
    if value is None:
        value = fk.get("ondelete")
    if value is None:
        return None
    value = str(value).strip().upper()
    return value or None


def _schema_snapshot(
    database_path: Path, tables: tuple[str, ...] = BUSINESS_TABLES
) -> dict[str, dict]:
    """Instantané stable du schéma des tables demandées (existantes)."""

    engine = create_engine(_sqlite_url(database_path))
    try:
        inspector = inspect(engine)
        existing = set(inspector.get_table_names())
        snapshot: dict[str, dict] = {}
        for table in tables:
            if table not in existing:
                continue
            snapshot[table] = {
                "columns": {
                    column["name"]: (str(column["type"]), column["nullable"])
                    for column in inspector.get_columns(table)
                },
                "indexes": {
                    index["name"]: (
                        tuple(index["column_names"]),
                        bool(index.get("unique")),
                    )
                    for index in inspector.get_indexes(table)
                },
                "unique_constraints": sorted(
                    (
                        (tuple(constraint["column_names"]), constraint.get("name"))
                        for constraint in inspector.get_unique_constraints(table)
                    ),
                    key=repr,
                ),
                "foreign_keys": sorted(
                    (
                        (
                            tuple(fk["constrained_columns"]),
                            fk["referred_table"],
                            tuple(fk["referred_columns"]),
                            _fk_ondelete(fk),
                        )
                        for fk in inspector.get_foreign_keys(table)
                    ),
                    key=repr,
                ),
            }
        return snapshot
    finally:
        engine.dispose()


def _assert_reflected_column(
    inspector,
    table_name: str,
    column_name: str,
    kind: str,
    *,
    length: int | None = None,
    nullable: bool | None = None,
) -> None:
    columns = {
        column["name"]: column for column in inspector.get_columns(table_name)
    }
    assert column_name in columns, (
        f"{table_name}.{column_name} absent de la table reflétée"
    )
    info = columns[column_name]
    reflected_type = info["type"]

    if kind == "integer":
        assert isinstance(reflected_type, sa.Integer) and not isinstance(
            reflected_type, sa.Boolean
        ), f"{table_name}.{column_name} : type attendu Integer"
    elif kind == "string":
        assert isinstance(reflected_type, sa.String), (
            f"{table_name}.{column_name} : type attendu String"
        )
        if length is not None:
            assert reflected_type.length == length, (
                f"{table_name}.{column_name} : longueur "
                f"{reflected_type.length} != {length}"
            )
    elif kind == "boolean":
        assert isinstance(reflected_type, sa.Boolean), (
            f"{table_name}.{column_name} : type attendu Boolean"
        )
    elif kind == "datetime":
        assert isinstance(reflected_type, sa.DateTime), (
            f"{table_name}.{column_name} : type attendu DateTime"
        )
    elif kind == "date":
        assert isinstance(reflected_type, sa.Date) and not isinstance(
            reflected_type, sa.DateTime
        ), f"{table_name}.{column_name} : type attendu Date"
    elif kind == "json":
        assert isinstance(reflected_type, sa.JSON) or str(
            reflected_type
        ).upper() == "JSON", f"{table_name}.{column_name} : type attendu JSON"
    else:  # pragma: no cover - garde-fou pour les développeurs
        raise AssertionError(f"Type de colonne inconnu : {kind}")

    if nullable is not None:
        assert info["nullable"] is nullable, (
            f"{table_name}.{column_name} : nullabilité incohérente"
        )


def _assert_table_schema(
    inspector,
    table_name: str,
    expected: dict[str, tuple[str, int | None, bool | None]],
) -> None:
    columns = {
        column["name"] for column in inspector.get_columns(table_name)
    }
    assert columns == set(expected), (
        f"{table_name} : colonnes {sorted(columns)} != {sorted(expected)}"
    )
    for column_name, (kind, length, nullable) in expected.items():
        _assert_reflected_column(
            inspector,
            table_name,
            column_name,
            kind,
            length=length,
            nullable=nullable,
        )


def _unique_column_sets(inspector, table_name: str) -> set[tuple[str, ...]]:
    # Selon la version de SQLAlchemy, SQLite peut exposer l'autoindex
    # (nom ``sqlite_autoindex_...``) ou la contrainte nommée. On accepte les
    # deux, en vérifiant les colonnes et le nom dans le DDL d'origine.
    columns = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints(table_name)
    }
    columns |= {
        tuple(index["column_names"])
        for index in inspector.get_indexes(table_name)
        if index.get("unique")
    }
    return columns


def _table_ddl(engine, table_name: str) -> str:
    with engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT sql FROM sqlite_master "
                "WHERE type = 'table' AND name = :name"
            ),
            {"name": table_name},
        ).scalar_one()


def _assert_foreign_key(
    inspector,
    table_name: str,
    column: str,
    referred_table: str,
    *,
    ondelete: str | None = None,
) -> None:
    expected_ondelete = ondelete.upper() if ondelete is not None else None
    matches = [
        fk
        for fk in inspector.get_foreign_keys(table_name)
        if fk["constrained_columns"] == [column]
        and fk["referred_table"] == referred_table
        and fk["referred_columns"] == ["id"]
    ]
    assert matches, (
        f"{table_name}.{column} : FK vers {referred_table}.id absente"
    )
    assert any(_fk_ondelete(fk) == expected_ondelete for fk in matches), (
        f"{table_name}.{column} : ON DELETE attendu {expected_ondelete!r}, "
        f"obtenu {[_fk_ondelete(fk) for fk in matches]!r}"
    )


def _assert_index(
    inspector,
    table_name: str,
    index_name: str,
    expected_columns: list[str],
    *,
    unique: bool,
) -> None:
    indexes = {
        index["name"]: index for index in inspector.get_indexes(table_name)
    }
    assert index_name in indexes, f"index {index_name} absent de {table_name}"
    assert bool(indexes[index_name]["unique"]) is unique
    assert indexes[index_name]["column_names"] == expected_columns


def _assert_models_match_columns(inspector, model) -> None:
    table = model.__table__
    reflected = {
        column["name"]: column for column in inspector.get_columns(table.name)
    }
    assert set(reflected) == {column.name for column in table.columns}

    for column in table.columns:
        info = reflected[column.name]
        # SQLite (PRAGMA table_info) ne reflète pas NOT NULL sur une PK
        # ``INTEGER PRIMARY KEY`` : on ignore la nullabilité des PK.
        if not column.primary_key:
            assert info["nullable"] == column.nullable, (
                f"{table.name}.{column.name} : nullabilité incohérente"
            )
        reflected_type = info["type"]
        if isinstance(column.type, sa.Boolean):
            assert isinstance(reflected_type, sa.Boolean), (
                f"{table.name}.{column.name} : type attendu Boolean"
            )
        elif isinstance(column.type, sa.Integer):
            assert isinstance(reflected_type, sa.Integer) and not isinstance(
                reflected_type, sa.Boolean
            ), f"{table.name}.{column.name} : type attendu Integer"
        elif isinstance(column.type, sa.DateTime):
            assert isinstance(reflected_type, sa.DateTime), (
                f"{table.name}.{column.name} : type attendu DateTime"
            )
        elif isinstance(column.type, sa.Date):
            assert isinstance(reflected_type, sa.Date), (
                f"{table.name}.{column.name} : type attendu Date"
            )
        elif isinstance(column.type, sa.JSON):
            assert isinstance(reflected_type, sa.JSON) or str(
                reflected_type
            ).upper() == "JSON", f"{table.name}.{column.name} : type attendu JSON"
        elif isinstance(column.type, sa.String):
            assert isinstance(reflected_type, sa.String), (
                f"{table.name}.{column.name} : type attendu String"
            )
            assert reflected_type.length == column.type.length, (
                f"{table.name}.{column.name} : longueur incohérente"
            )


# Colonnes attendues au schéma 0002 (ancien schéma avec provider/provider_id
# et crest_url, sans identifiants externes).
SCHEMA_0002_EXPECTED_COLUMNS: dict[
    str, dict[str, tuple[str, int | None, bool | None]]
] = {
    "users": {
        "id": ("integer", None, None),
        "email": ("string", 320, False),
        "password_hash": ("string", 512, False),
        "display_name": ("string", 60, True),
        "created_at": ("datetime", None, False),
    },
    "user_favorites": {
        "id": ("integer", None, None),
        "user_id": ("integer", None, False),
        "kind": ("string", 16, False),
        "ref": ("string", 32, False),
        "label": ("string", 80, True),
        "created_at": ("datetime", None, False),
    },
    "clubs": {
        "id": ("integer", None, None),
        "provider": ("string", 32, False),
        "provider_id": ("integer", None, False),
        "name": ("string", 120, False),
        "short_name": ("string", 60, True),
        "country": ("string", 80, True),
        "founded": ("integer", None, True),
        "address": ("string", 255, True),
        "stadium": ("string", 120, True),
        "website": ("string", 255, True),
        "coach": ("string", 120, True),
        "coach_nationality": ("string", 80, True),
        "crest_url": ("string", 255, True),
        "data_complete": ("boolean", None, False),
        "last_updated": ("datetime", None, False),
        "created_at": ("datetime", None, False),
    },
    "club_competitions": {
        "id": ("integer", None, None),
        "club_id": ("integer", None, False),
        "competition_code": ("string", 8, False),
    },
    "players": {
        "id": ("integer", None, None),
        "provider": ("string", 32, False),
        "provider_id": ("integer", None, False),
        "name": ("string", 120, False),
        "position": ("string", 20, True),
        "date_of_birth": ("date", None, True),
        "nationality": ("string", 80, True),
        "club_id": ("integer", None, True),
        "last_updated": ("datetime", None, False),
    },
}


def _assert_schema_0002(database_path: Path) -> None:
    """Vérifie le schéma exact de la révision 0002_clubs_players."""

    engine = create_engine(_sqlite_url(database_path))
    try:
        inspector = inspect(engine)

        tables = set(inspector.get_table_names())
        assert tables - {"alembic_version"} == set(SCHEMA_0002_TABLES)

        for table_name, expected in SCHEMA_0002_EXPECTED_COLUMNS.items():
            _assert_table_schema(inspector, table_name, expected)

        # Les nouveaux champs de 0003 et les tables d'identifiants externes
        # ne doivent pas exister au schéma 0002.
        clubs_columns = {
            column["name"] for column in inspector.get_columns("clubs")
        }
        assert {
            "tla",
            "colors",
            "extra",
            "locked_fields",
            "source",
            "fetched_at",
        }.isdisjoint(clubs_columns)
        players_columns = {
            column["name"] for column in inspector.get_columns("players")
        }
        assert {
            "shirt_number",
            "extra",
            "locked_fields",
            "source",
            "fetched_at",
            "created_at",
        }.isdisjoint(players_columns)

        _assert_index(
            inspector, "users", "ix_users_email", ["email"], unique=True
        )
        _assert_index(
            inspector,
            "user_favorites",
            "ix_user_favorites_user_id",
            ["user_id"],
            unique=False,
        )
        assert ("user_id", "kind", "ref") in _unique_column_sets(
            inspector, "user_favorites"
        )
        assert "uq_user_favorites_user_kind_ref" in _table_ddl(
            engine, "user_favorites"
        )
        _assert_foreign_key(inspector, "user_favorites", "user_id", "users")

        assert ("provider", "provider_id") in _unique_column_sets(
            inspector, "clubs"
        )
        assert "uq_clubs_provider_provider_id" in _table_ddl(engine, "clubs")

        _assert_index(
            inspector,
            "club_competitions",
            "ix_club_competitions_club_id",
            ["club_id"],
            unique=False,
        )
        _assert_index(
            inspector,
            "club_competitions",
            "ix_club_competitions_competition_code",
            ["competition_code"],
            unique=False,
        )
        assert ("club_id", "competition_code") in _unique_column_sets(
            inspector, "club_competitions"
        )
        assert "uq_club_competitions_club_competition" in _table_ddl(
            engine, "club_competitions"
        )
        _assert_foreign_key(
            inspector,
            "club_competitions",
            "club_id",
            "clubs",
            ondelete="CASCADE",
        )

        _assert_index(
            inspector, "players", "ix_players_club_id", ["club_id"], unique=False
        )
        assert ("provider", "provider_id") in _unique_column_sets(
            inspector, "players"
        )
        assert "uq_players_provider_provider_id" in _table_ddl(engine, "players")
        _assert_foreign_key(
            inspector, "players", "club_id", "clubs", ondelete="SET NULL"
        )
    finally:
        engine.dispose()


def _assert_expected_schema(database_path: Path) -> None:
    engine = create_engine(_sqlite_url(database_path))
    try:
        inspector = inspect(engine)

        tables = set(inspector.get_table_names())
        # Alembic ajoute sa propre table de versions : tolérée, mais rien
        # d'autre que les sept tables métier.
        assert tables - {"alembic_version"} == set(BUSINESS_TABLES)

        for model in (
            db.User,
            db.UserFavorite,
            db.Club,
            db.ClubCompetition,
            db.Player,
            db.ClubExternalId,
            db.PlayerExternalId,
        ):
            _assert_models_match_columns(inspector, model)

        _assert_index(inspector, "users", "ix_users_email", ["email"], unique=True)
        _assert_index(
            inspector,
            "user_favorites",
            "ix_user_favorites_user_id",
            ["user_id"],
            unique=False,
        )
        assert ("user_id", "kind", "ref") in _unique_column_sets(
            inspector, "user_favorites"
        )
        assert "uq_user_favorites_user_kind_ref" in _table_ddl(
            engine, "user_favorites"
        )
        _assert_foreign_key(inspector, "user_favorites", "user_id", "users")

        # clubs : plus de provider/provider_id ni crest_url, plus de contrainte
        # unique provider ; nouveaux champs flexibles présents.
        clubs_columns = {
            column["name"] for column in inspector.get_columns("clubs")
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
        assert _unique_column_sets(inspector, "clubs") == set()
        assert "uq_clubs_provider_provider_id" not in _table_ddl(engine, "clubs")

        _assert_index(
            inspector,
            "club_competitions",
            "ix_club_competitions_club_id",
            ["club_id"],
            unique=False,
        )
        _assert_index(
            inspector,
            "club_competitions",
            "ix_club_competitions_competition_code",
            ["competition_code"],
            unique=False,
        )
        assert ("club_id", "competition_code") in _unique_column_sets(
            inspector, "club_competitions"
        )
        assert "uq_club_competitions_club_competition" in _table_ddl(
            engine, "club_competitions"
        )
        _assert_foreign_key(
            inspector,
            "club_competitions",
            "club_id",
            "clubs",
            ondelete="CASCADE",
        )

        # players : plus de provider/provider_id, champs flexibles présents.
        players_columns = {
            column["name"] for column in inspector.get_columns("players")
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
        _assert_index(
            inspector, "players", "ix_players_club_id", ["club_id"], unique=False
        )
        assert _unique_column_sets(inspector, "players") == set()
        assert "uq_players_provider_provider_id" not in _table_ddl(engine, "players")
        _assert_foreign_key(
            inspector, "players", "club_id", "clubs", ondelete="SET NULL"
        )

        # club_external_ids : index, deux contraintes uniques nommées, FK CASCADE.
        _assert_index(
            inspector,
            "club_external_ids",
            "ix_club_external_ids_club_id",
            ["club_id"],
            unique=False,
        )
        club_external_unique = _unique_column_sets(
            inspector, "club_external_ids"
        )
        assert ("provider", "provider_id") in club_external_unique
        assert ("club_id", "provider") in club_external_unique
        club_external_ddl = _table_ddl(engine, "club_external_ids")
        assert "uq_club_external_ids_provider_provider_id" in club_external_ddl
        assert "uq_club_external_ids_club_id_provider" in club_external_ddl
        _assert_foreign_key(
            inspector,
            "club_external_ids",
            "club_id",
            "clubs",
            ondelete="CASCADE",
        )

        # player_external_ids : index, deux contraintes uniques nommées, FK CASCADE.
        _assert_index(
            inspector,
            "player_external_ids",
            "ix_player_external_ids_player_id",
            ["player_id"],
            unique=False,
        )
        player_external_unique = _unique_column_sets(
            inspector, "player_external_ids"
        )
        assert ("provider", "provider_id") in player_external_unique
        assert ("player_id", "provider") in player_external_unique
        player_external_ddl = _table_ddl(engine, "player_external_ids")
        assert "uq_player_external_ids_provider_provider_id" in player_external_ddl
        assert "uq_player_external_ids_player_id_provider" in player_external_ddl
        _assert_foreign_key(
            inspector,
            "player_external_ids",
            "player_id",
            "players",
            ondelete="CASCADE",
        )
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 0. La tête Alembic est lue dynamiquement et correspond à 0003_clubs_flexible
# ---------------------------------------------------------------------------


def test_alembic_head_is_0003_clubs_flexible():
    cfg = _alembic_config()
    head = _alembic_head(cfg)
    assert head == FLEXIBLE_REVISION


# ---------------------------------------------------------------------------
# 1. Chemin complet : upgrade 0001 -> 0002 -> head
# ---------------------------------------------------------------------------


def test_upgrade_path_baseline_to_head_creates_expected_schema(
    tmp_path, clean_db_env
):
    database_path = tmp_path / "pitchside_upgrade.db"
    _configure_migration_env(clean_db_env, database_path)
    cfg = _alembic_config()
    head = _alembic_head(cfg)
    assert head == FLEXIBLE_REVISION

    # --- 0001_baseline -----------------------------------------------------
    command.upgrade(cfg, BASELINE_REVISION)
    assert _table_names(database_path) - {"alembic_version"} == set(
        BASELINE_TABLES
    )
    assert _current_revision(database_path) == BASELINE_REVISION
    baseline_snapshot = _schema_snapshot(database_path, BASELINE_TABLES)

    # --- 0002_clubs_players -------------------------------------------------
    command.upgrade(cfg, CLUBS_PLAYERS_REVISION)
    assert _table_names(database_path) - {"alembic_version"} == set(
        SCHEMA_0002_TABLES
    )
    assert _current_revision(database_path) == CLUBS_PLAYERS_REVISION
    _assert_schema_0002(database_path)

    # --- head (0003_clubs_flexible) ----------------------------------------
    command.upgrade(cfg, "head")
    _assert_expected_schema(database_path)
    assert _table_names(database_path) - {"alembic_version"} == set(
        BUSINESS_TABLES
    )
    assert _current_revision(database_path) == head
    assert (
        _schema_snapshot(database_path, BASELINE_TABLES) == baseline_snapshot
    )

    # ``alembic check`` compare les modèles (``db.Base.metadata``) à la base
    # réellement migrée : aucune opération ne doit être détectée.
    command.check(cfg)


# ---------------------------------------------------------------------------
# 2. downgrade base
# ---------------------------------------------------------------------------


def test_downgrade_base_removes_tables(tmp_path, clean_db_env):
    database_path = tmp_path / "pitchside_downgrade.db"
    _configure_migration_env(clean_db_env, database_path)
    cfg = _alembic_config()

    command.upgrade(cfg, "head")
    assert set(BUSINESS_TABLES) <= _table_names(database_path)

    command.downgrade(cfg, "base")

    remaining = _table_names(database_path)
    for table in BUSINESS_TABLES:
        assert table not in remaining
    # La table de versions Alembic subsiste, mais ne contient plus de révision.
    assert _current_revision(database_path) is None


# ---------------------------------------------------------------------------
# 3. downgrade -1 depuis head restaure exactement le schéma 0002
# ---------------------------------------------------------------------------


def test_downgrade_minus_one_restores_schema_0002(tmp_path, clean_db_env):
    database_path = tmp_path / "pitchside_downgrade_minus_one.db"
    _configure_migration_env(clean_db_env, database_path)
    cfg = _alembic_config()
    head = _alembic_head(cfg)

    # Référence : schéma 0002 tel que produit par la migration 0002.
    command.upgrade(cfg, CLUBS_PLAYERS_REVISION)
    _assert_schema_0002(database_path)
    assert _current_revision(database_path) == CLUBS_PLAYERS_REVISION
    snapshot_before = _schema_snapshot(database_path, SCHEMA_0002_TABLES)

    # Passage en tête.
    command.upgrade(cfg, "head")
    assert _current_revision(database_path) == head
    assert _table_names(database_path) - {"alembic_version"} == set(
        BUSINESS_TABLES
    )

    # Retour à 0002.
    command.downgrade(cfg, "-1")

    remaining = _table_names(database_path)
    assert remaining - {"alembic_version"} == set(SCHEMA_0002_TABLES)
    for table in EXTERNAL_ID_TABLES:
        assert table not in remaining
    assert _current_revision(database_path) == CLUBS_PLAYERS_REVISION
    _assert_schema_0002(database_path)
    assert (
        _schema_snapshot(database_path, SCHEMA_0002_TABLES) == snapshot_before
    )


# ---------------------------------------------------------------------------
# 4. upgrade 0002 -> 0003 refusé si une table clubs/compétitions/joueurs
#    contient au moins une ligne
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "non_empty_table", ["clubs", "club_competitions", "players"]
)
def test_upgrade_to_0003_refuses_non_empty_tables(
    tmp_path, clean_db_env, non_empty_table
):
    database_path = tmp_path / f"pitchside_non_empty_{non_empty_table}.db"
    _configure_migration_env(clean_db_env, database_path)
    cfg = _alembic_config()

    command.upgrade(cfg, CLUBS_PLAYERS_REVISION)
    assert _current_revision(database_path) == CLUBS_PLAYERS_REVISION

    engine = create_engine(_sqlite_url(database_path))
    try:
        with engine.begin() as connection:
            now = "2026-01-01 00:00:00"
            if non_empty_table == "clubs":
                connection.execute(
                    text(
                        "INSERT INTO clubs "
                        "(provider, provider_id, name, last_updated, created_at) "
                        "VALUES ('test', 1, 'Club Test', :now, :now)"
                    ),
                    {"now": now},
                )
            elif non_empty_table == "club_competitions":
                connection.execute(
                    text(
                        "INSERT INTO clubs "
                        "(provider, provider_id, name, last_updated, created_at) "
                        "VALUES ('test', 1, 'Club Test', :now, :now)"
                    ),
                    {"now": now},
                )
                club_id = connection.execute(
                    text("SELECT id FROM clubs")
                ).scalar_one()
                connection.execute(
                    text(
                        "INSERT INTO club_competitions "
                        "(club_id, competition_code) VALUES (:club_id, 'PL')"
                    ),
                    {"club_id": club_id},
                )
            else:
                connection.execute(
                    text(
                        "INSERT INTO players "
                        "(provider, provider_id, name, club_id, last_updated) "
                        "VALUES ('test', 10, 'Player Test', NULL, :now)"
                    ),
                    {"now": now},
                )
    finally:
        engine.dispose()

    with pytest.raises(RuntimeError):
        command.upgrade(cfg, "head")

    # La base reste dans un état propre et inchangé (révision 0002).
    assert _current_revision(database_path) == CLUBS_PLAYERS_REVISION
    remaining = _table_names(database_path)
    assert remaining - {"alembic_version"} == set(SCHEMA_0002_TABLES)
    for table in EXTERNAL_ID_TABLES:
        assert table not in remaining


# ---------------------------------------------------------------------------
# 5. stamp head sur une base créée par create_all()
# ---------------------------------------------------------------------------


def test_stamp_head_on_create_all_database(tmp_path, clean_db_env):
    database_path = tmp_path / "pitchside_stamp.db"
    _configure_migration_env(clean_db_env, database_path)
    cfg = _alembic_config()
    head = _alembic_head(cfg)

    engine = create_engine(_sqlite_url(database_path))
    try:
        db.Base.metadata.create_all(bind=engine)
    finally:
        engine.dispose()

    assert _table_names(database_path) == set(BUSINESS_TABLES)
    before = _schema_snapshot(database_path)
    assert set(before) == set(BUSINESS_TABLES)

    command.stamp(cfg, "head")

    assert _current_revision(database_path) == head
    assert _table_names(database_path) - {"alembic_version"} == set(
        BUSINESS_TABLES
    )
    # ``alembic check`` ne signale aucune différence après le stamp.
    command.check(cfg)
    assert _schema_snapshot(database_path) == before


# ---------------------------------------------------------------------------
# 6. Priorité et normalisation de get_migration_database_url()
# ---------------------------------------------------------------------------


def test_migration_url_priority_and_normalization(clean_db_env):
    monkeypatch = clean_db_env

    # MIGRATION_DATABASE_URL (connexion directe) prioritaire sur DATABASE_URL
    # (connexion poolée).
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "postgresql://user:secret@direct.example.neon.tech/pitchside",
    )
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://user:secret@direct-pooler.example.neon.tech/pitchside",
    )
    assert db.get_migration_database_url() == (
        "postgresql+psycopg://user:secret@direct.example.neon.tech/pitchside"
    )

    # Valeur vide (ou blancs) : repli sur DATABASE_URL.
    monkeypatch.setenv("MIGRATION_DATABASE_URL", "   ")
    assert db.get_migration_database_url() == (
        "postgresql+psycopg://user:secret@direct-pooler.example.neon.tech/pitchside"
    )

    # Absente : repli sur DATABASE_URL.
    monkeypatch.delenv("MIGRATION_DATABASE_URL")
    assert db.get_migration_database_url() == (
        "postgresql+psycopg://user:secret@direct-pooler.example.neon.tech/pitchside"
    )

    # Normalisation de chaque source.
    monkeypatch.setenv("MIGRATION_DATABASE_URL", "postgres://a:b@host/db")
    assert db.get_migration_database_url() == "postgresql+psycopg://a:b@host/db"

    monkeypatch.setenv("MIGRATION_DATABASE_URL", "postgresql://a:b@host/db")
    assert db.get_migration_database_url() == "postgresql+psycopg://a:b@host/db"

    monkeypatch.delenv("MIGRATION_DATABASE_URL")
    monkeypatch.setenv("DATABASE_URL", "postgres://c:d@host/db")
    assert db.get_migration_database_url() == "postgresql+psycopg://c:d@host/db"

    monkeypatch.setenv("DATABASE_URL", "postgresql://c:d@host/db")
    assert db.get_migration_database_url() == "postgresql+psycopg://c:d@host/db"

    # Les deux absentes : repli SQLite en development/test (simple chaîne,
    # aucune connexion ni création de fichier).
    monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("APP_ENV", "test")
    assert db.get_migration_database_url() == "sqlite:///./dev.db"
    monkeypatch.setenv("APP_ENV", "development")
    assert db.get_migration_database_url() == "sqlite:///./dev.db"

    # Hors development/test : erreur explicite (APP_ENV absent => production).
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(RuntimeError):
        db.get_migration_database_url()
    monkeypatch.delenv("APP_ENV")
    with pytest.raises(RuntimeError):
        db.get_migration_database_url()


# ---------------------------------------------------------------------------
# 7. Aucune URL/secret dans alembic.ini ni dans les sorties d'upgrade
# ---------------------------------------------------------------------------


def test_no_url_in_alembic_ini_or_logs(
    tmp_path, clean_db_env, capsys, caplog, monkeypatch
):
    ini_text = ALEMBIC_INI.read_text(encoding="utf-8")
    lowered = ini_text.lower()

    assert "://" not in ini_text
    for forbidden in ("postgres", "sqlite", "password"):
        assert forbidden not in lowered, f"alembic.ini contient {forbidden!r}"

    # Toute mention de sqlalchemy.url doit être commentée.
    for line in ini_text.splitlines():
        if "sqlalchemy.url" in line.lower():
            assert line.strip().startswith("#"), line

    marker = "pitchside_migration_marker_9c4f1a7e"
    database_path = tmp_path / f"{marker}.db"
    url = _configure_migration_env(clean_db_env, database_path)
    cfg = _alembic_config()
    head = _alembic_head(cfg)

    # ``env.py`` appelle fileConfig : on le neutralise ici pour conserver le
    # handler de ``caplog`` et capturer réellement les logs Alembic.
    monkeypatch.setattr(logging.config, "fileConfig", lambda *args, **kwargs: None)
    caplog.set_level(logging.INFO)

    command.upgrade(cfg, "head")

    captured = capsys.readouterr()
    combined = "\n".join((captured.out, captured.err, caplog.text))

    assert marker not in combined
    assert url not in combined
    assert "secret" not in combined.lower()

    # L'upgrade a bien eu lieu malgré la capture (test non vide).
    assert set(BUSINESS_TABLES) <= _table_names(database_path)
    assert _current_revision(database_path) == head
    assert head == FLEXIBLE_REVISION


# ---------------------------------------------------------------------------
# 8. .env.example : placeholders uniquement
# ---------------------------------------------------------------------------


def test_env_example_contains_only_placeholders():
    env_example = ROOT / ".env.example"
    assert env_example.exists()

    values: dict[str, str] = {}
    for line in env_example.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        values[key.strip()] = value.strip()

    assert values.get("FOOTBALL_DATA_API_KEY", "") == ""

    for key in ("DATABASE_URL", "MIGRATION_DATABASE_URL"):
        assert key in values, f"{key} absent de .env.example"
        value = values[key]
        assert "<user>" in value and "<password>" in value, (
            f"{key} doit utiliser des placeholders <user>/<password>"
        )
        # Aucun jeton long ressemblant à un secret réel.
        assert re.search(r"[A-Za-z0-9_\-]{24,}", value) is None

    for key, value in values.items():
        assert not re.search(
            r"(?i)(sk[-_][a-z0-9]{10,}|eyJ[a-z0-9_\-]{10,})", value
        ), f"{key} semble contenir un secret réel"
