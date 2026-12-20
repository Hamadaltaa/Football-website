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
BASELINE_TABLES = ("users", "user_favorites")
NEW_TABLES = ("clubs", "club_competitions", "players")
BUSINESS_TABLES = BASELINE_TABLES + NEW_TABLES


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
                    tuple(constraint["column_names"])
                    for constraint in inspector.get_unique_constraints(table)
                ),
                "foreign_keys": sorted(
                    (
                        tuple(fk["constrained_columns"]),
                        fk["referred_table"],
                        tuple(fk["referred_columns"]),
                    )
                    for fk in inspector.get_foreign_keys(table)
                ),
            }
        return snapshot
    finally:
        engine.dispose()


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
        if isinstance(column.type, sa.String):
            assert isinstance(info["type"], sa.String), (
                f"{table.name}.{column.name} : type attendu String"
            )
            assert info["type"].length == column.type.length
        elif isinstance(column.type, sa.DateTime):
            assert isinstance(info["type"], sa.DateTime), (
                f"{table.name}.{column.name} : type attendu DateTime"
            )


def _assert_expected_schema(database_path: Path) -> None:
    engine = create_engine(_sqlite_url(database_path))
    try:
        inspector = inspect(engine)

        tables = set(inspector.get_table_names())
        # Alembic ajoute sa propre table de versions : tolérée, mais rien
        # d'autre que les cinq tables métier.
        assert tables - {"alembic_version"} == set(BUSINESS_TABLES)

        for model in (
            db.User,
            db.UserFavorite,
            db.Club,
            db.ClubCompetition,
            db.Player,
        ):
            _assert_models_match_columns(inspector, model)

        def table_ddl(table_name: str) -> str:
            with engine.connect() as connection:
                return connection.execute(
                    text(
                        "SELECT sql FROM sqlite_master "
                        "WHERE type = 'table' AND name = :name"
                    ),
                    {"name": table_name},
                ).scalar_one()

        def unique_columns(table_name: str) -> set[tuple[str, ...]]:
            # Selon la version de SQLAlchemy, SQLite peut exposer l'autoindex
            # (nom ``sqlite_autoindex_...``) ou la contrainte nommée. On
            # accepte les deux, en vérifiant les colonnes et le nom dans le
            # DDL d'origine.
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

        def has_foreign_key(
            table_name: str, column: str, referred_table: str
        ) -> bool:
            return any(
                fk["constrained_columns"] == [column]
                and fk["referred_table"] == referred_table
                and fk["referred_columns"] == ["id"]
                for fk in inspector.get_foreign_keys(table_name)
            )

        users_indexes = {
            index["name"]: index for index in inspector.get_indexes("users")
        }
        assert "ix_users_email" in users_indexes
        assert bool(users_indexes["ix_users_email"]["unique"])
        assert users_indexes["ix_users_email"]["column_names"] == ["email"]

        favorites_indexes = {
            index["name"]: index
            for index in inspector.get_indexes("user_favorites")
        }
        assert "ix_user_favorites_user_id" in favorites_indexes
        assert not favorites_indexes["ix_user_favorites_user_id"]["unique"]
        assert favorites_indexes["ix_user_favorites_user_id"]["column_names"] == [
            "user_id"
        ]
        assert ("user_id", "kind", "ref") in unique_columns("user_favorites")
        assert has_foreign_key("user_favorites", "user_id", "users")
        assert "uq_user_favorites_user_kind_ref" in table_ddl("user_favorites")

        # clubs : contrainte unique (provider, provider_id).
        assert ("provider", "provider_id") in unique_columns("clubs")
        assert "uq_clubs_provider_provider_id" in table_ddl("clubs")

        # club_competitions : index, contrainte unique composite et FK clubs.
        competitions_indexes = {
            index["name"]: index
            for index in inspector.get_indexes("club_competitions")
        }
        for index_name, column_name in (
            ("ix_club_competitions_club_id", "club_id"),
            ("ix_club_competitions_competition_code", "competition_code"),
        ):
            assert index_name in competitions_indexes
            assert not competitions_indexes[index_name]["unique"]
            assert competitions_indexes[index_name]["column_names"] == [
                column_name
            ]
        assert ("club_id", "competition_code") in unique_columns(
            "club_competitions"
        )
        assert has_foreign_key("club_competitions", "club_id", "clubs")
        assert (
            "uq_club_competitions_club_competition"
            in table_ddl("club_competitions")
        )

        # players : index club_id, contrainte unique et FK clubs.
        players_indexes = {
            index["name"]: index for index in inspector.get_indexes("players")
        }
        assert "ix_players_club_id" in players_indexes
        assert not players_indexes["ix_players_club_id"]["unique"]
        assert players_indexes["ix_players_club_id"]["column_names"] == [
            "club_id"
        ]
        assert ("provider", "provider_id") in unique_columns("players")
        assert has_foreign_key("players", "club_id", "clubs")
        assert "uq_players_provider_provider_id" in table_ddl("players")
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 1. Chemin complet : upgrade 0001_baseline puis upgrade head
# ---------------------------------------------------------------------------


def test_upgrade_path_baseline_to_head_creates_expected_schema(
    tmp_path, clean_db_env
):
    database_path = tmp_path / "pitchside_upgrade.db"
    _configure_migration_env(clean_db_env, database_path)
    cfg = _alembic_config()
    head = _alembic_head(cfg)

    command.upgrade(cfg, BASELINE_REVISION)
    assert _table_names(database_path) - {"alembic_version"} == set(
        BASELINE_TABLES
    )
    assert _current_revision(database_path) == BASELINE_REVISION
    baseline_snapshot = _schema_snapshot(database_path, BASELINE_TABLES)

    command.upgrade(cfg, "head")
    _assert_expected_schema(database_path)
    assert _table_names(database_path) - {"alembic_version"} == set(
        BUSINESS_TABLES
    )
    assert _current_revision(database_path) == head
    assert (
        _schema_snapshot(database_path, BASELINE_TABLES)
        == baseline_snapshot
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
# 3. downgrade -1 depuis head : seules les tables de 0002 disparaissent
# ---------------------------------------------------------------------------


def test_downgrade_minus_one_removes_new_tables(tmp_path, clean_db_env):
    database_path = tmp_path / "pitchside_downgrade_minus_one.db"
    _configure_migration_env(clean_db_env, database_path)
    cfg = _alembic_config()
    head = _alembic_head(cfg)

    command.upgrade(cfg, "head")
    assert _current_revision(database_path) == head
    assert _table_names(database_path) - {"alembic_version"} == set(
        BUSINESS_TABLES
    )
    baseline_snapshot = _schema_snapshot(database_path, BASELINE_TABLES)

    command.downgrade(cfg, "-1")

    remaining = _table_names(database_path)
    assert remaining - {"alembic_version"} == set(BASELINE_TABLES)
    for table in NEW_TABLES:
        assert table not in remaining
    assert _current_revision(database_path) == BASELINE_REVISION
    assert (
        _schema_snapshot(database_path, BASELINE_TABLES)
        == baseline_snapshot
    )


# ---------------------------------------------------------------------------
# 4. stamp head sur une base créée par create_all()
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
    # ``alembic check`` ne signale aucune différence après le stamp.
    command.check(cfg)
    assert _schema_snapshot(database_path) == before


# ---------------------------------------------------------------------------
# 5. Priorité et normalisation de get_migration_database_url()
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
# 6. Aucune URL/secret dans alembic.ini ni dans les sorties d'upgrade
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


# ---------------------------------------------------------------------------
# 7. .env.example : placeholders uniquement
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
