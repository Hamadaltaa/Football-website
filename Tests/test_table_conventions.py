"""Tests des conventions de schéma Pitchside (ARCHITECTURE.md section 1).

Parcourt ``db.Base.metadata.tables`` sans modifier ``db.py``. La liste des
tables non conformes actuelles est explicite et fermée : toute nouvelle table
hors de cette liste doit respecter les règles de données métier.
"""

from __future__ import annotations

import os
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["APP_ENV"] = "test"
os.environ.setdefault(
    "JWT_SECRET", "pitchside-test-secret-0123456789abcdefghijklmnopqrstuvwxyz"
)
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.pop("MIGRATION_DATABASE_URL", None)

from sqlalchemy import (  # noqa: E402
    JSON,
    CheckConstraint,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
)

import db  # noqa: E402

BETTING_PATTERN = re.compile(r"(?i)(bet|odds|cote|bookmaker|wager|stake|pari)")


def _strip_diacritics(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _matches_betting_pattern(value: str) -> bool:
    return BETTING_PATTERN.search(_strip_diacritics(value)) is not None

# Liste fermée des tables actuelles explicitement exceptées par
# ARCHITECTURE.md section 1.1 (aucune nouvelle exception sans décision).
NON_CONFORMING_TABLES = frozenset(
    {
        "users",
        "user_favorites",
        "club_competitions",
        "club_external_ids",
        "player_external_ids",
        "match_external_ids",
        "import_runs",
    }
)

REQUIRED_DATA_COLUMNS = (
    "source",
    "extra",
    "locked_fields",
    "created_at",
    "last_updated",
)

EXTERNAL_ID_TABLES = {
    "club_external_ids": ("club_id", "clubs"),
    "player_external_ids": ("player_id", "players"),
    "match_external_ids": ("match_id", "matches"),
}

# Liste fermée des tables actuelles dont les clés étrangères ne sont pas
# nommées avec le préfixe ``fk_`` (elles sont antérieures à la convention 4).
UNNAMED_FK_EXCEPTION_TABLES = frozenset(
    {
        "user_favorites",
        "club_competitions",
        "players",
        "club_external_ids",
        "player_external_ids",
        "seasons",
        "matches",
        "match_team_stats",
        "match_external_ids",
    }
)


def _tables() -> dict:
    return dict(db.Base.metadata.tables)


def test_liste_exceptions_fermee_et_tables_attendues():
    tables = _tables()
    assert NON_CONFORMING_TABLES <= set(tables)
    # Toute table hors liste d'exceptions doit exister et être conforme aux
    # colonnes de données métier ; on calcule l'ensemble réel des tables non
    # conformes et il doit être exactement égal à la liste fermée.
    actually_non_conforming = {
        name
        for name, table in tables.items()
        if not all(column in table.c for column in REQUIRED_DATA_COLUMNS)
    }
    assert actually_non_conforming == set(NON_CONFORMING_TABLES)


def test_id_cle_primaire_interne_sur_chaque_table():
    for table_name, table in _tables().items():
        primary_key = list(table.primary_key.columns)
        assert len(primary_key) == 1, table_name
        column = primary_key[0]
        assert column.name == "id", table_name
        assert isinstance(column.type, Integer), table_name
        assert column.autoincrement is not False, table_name


def test_aucune_colonne_ou_table_liee_aux_paris():
    for table_name, table in _tables().items():
        assert not _matches_betting_pattern(table_name), table_name
        for column in table.columns:
            assert not _matches_betting_pattern(column.name), (
                f"{table_name}.{column.name} : nom interdit (paris)"
            )


def test_controle_anti_paris_detecte_noms_accentues():
    assert _matches_betting_pattern("côté") is True
    assert _matches_betting_pattern("CÔTÉ") is True
    assert _matches_betting_pattern("cote_equipe") is True
    assert _matches_betting_pattern("equipe") is False


def test_contraintes_et_index_nommes():
    for table_name, table in _tables().items():
        for constraint in table.constraints:
            if isinstance(constraint, UniqueConstraint):
                assert constraint.name, f"{table_name} : UniqueConstraint sans nom"
                assert constraint.name.startswith("uq_"), (
                    f"{table_name} : {constraint.name} doit commencer par uq_"
                )
            elif isinstance(constraint, CheckConstraint):
                assert constraint.name, f"{table_name} : CheckConstraint sans nom"
                assert constraint.name.startswith("ck_"), (
                    f"{table_name} : {constraint.name} doit commencer par ck_"
                )
        for index in table.indexes:
            assert index.name, f"{table_name} : Index sans nom"
            assert index.name.startswith("ix_"), (
                f"{table_name} : {index.name} doit commencer par ix_"
            )


def test_colonnes_metier_presentes_sur_tables_non_exceptees():
    for table_name, table in _tables().items():
        if table_name in NON_CONFORMING_TABLES:
            continue
        for column_name in REQUIRED_DATA_COLUMNS:
            assert column_name in table.c, (
                f"{table_name} : colonne de métadonnées manquante {column_name!r}"
            )


def test_types_et_nullabilite_colonnes_metier():
    for table_name, table in _tables().items():
        if table_name in NON_CONFORMING_TABLES:
            continue

        source = table.c["source"]
        assert isinstance(source.type, String), f"{table_name}.source"
        assert source.type.length == 50, f"{table_name}.source : String(50) attendu"
        assert source.nullable is True, f"{table_name}.source doit être nullable"

        for column_name in ("extra", "locked_fields"):
            column = table.c[column_name]
            assert isinstance(column.type, JSON), f"{table_name}.{column_name}"
            assert column.nullable is True, (
                f"{table_name}.{column_name} doit être nullable"
            )

        for column_name in ("created_at", "last_updated"):
            column = table.c[column_name]
            assert isinstance(column.type, DateTime), f"{table_name}.{column_name}"
            assert column.type.timezone is True, (
                f"{table_name}.{column_name} : timezone=True attendu"
            )
            assert column.nullable is False, (
                f"{table_name}.{column_name} ne doit pas être nullable"
            )


def test_cles_etrangeres_nommees_avec_exceptions_fermees():
    tables = _tables()
    assert UNNAMED_FK_EXCEPTION_TABLES <= set(tables)

    actually_unnamed = {
        table_name
        for table_name, table in tables.items()
        if any(
            not fk.name or not fk.name.startswith("fk_")
            for fk in table.foreign_keys
        )
    }
    assert actually_unnamed == set(UNNAMED_FK_EXCEPTION_TABLES)

    for table_name, table in tables.items():
        if table_name in UNNAMED_FK_EXCEPTION_TABLES:
            continue
        for fk in table.foreign_keys:
            assert fk.name and fk.name.startswith("fk_"), (
                f"{table_name}.{fk.parent.name} : clé étrangère sans nom fk_"
            )


def test_tables_identifiants_externes_dediees_avec_provider_provider_id():
    tables = _tables()
    for table_name, (entity_column, target_table) in EXTERNAL_ID_TABLES.items():
        assert table_name in tables, table_name
        table = tables[table_name]
        assert "id" in table.c, table_name
        assert entity_column in table.c, f"{table_name}.{entity_column}"
        assert "provider" in table.c, f"{table_name}.provider"
        assert "provider_id" in table.c, f"{table_name}.provider_id"
        assert "provider" not in tables[target_table].c, target_table
        assert "provider_id" not in tables[target_table].c, target_table

        unique_sets = {
            frozenset(column.name for column in constraint.columns)
            for constraint in table.constraints
            if isinstance(constraint, UniqueConstraint)
        }
        assert frozenset({"provider", "provider_id"}) in unique_sets, (
            f"{table_name} : unique (provider, provider_id) manquante"
        )
        assert frozenset({entity_column, "provider"}) in unique_sets, (
            f"{table_name} : unique ({entity_column}, provider) manquante"
        )

        foreign_keys = [
            fk
            for fk in table.foreign_keys
            if fk.parent.name == entity_column
        ]
        assert foreign_keys, f"{table_name}.{entity_column} : clé étrangère absente"
        fk = foreign_keys[0]
        assert fk.column.table.name == target_table
        assert fk.column.name == "id"
        assert fk.ondelete == "CASCADE", f"{table_name} : ON DELETE CASCADE attendu"
