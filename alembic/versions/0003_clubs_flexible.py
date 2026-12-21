"""Schéma clubs et joueurs flexible avec identifiants externes.

Revision ID: 0003_clubs_flexible
Revises: 0002_clubs_players
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_clubs_flexible"
down_revision: str | None = "0002_clubs_players"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ensure_tables_empty(table_names: Sequence[str]) -> None:
    bind = op.get_bind()
    for table_name in table_names:
        row = bind.execute(sa.text(f"SELECT 1 FROM {table_name} LIMIT 1")).first()
        if row is not None:
            raise RuntimeError(
                f"La table '{table_name}' contient au moins une ligne : "
                "tables vides exigées avant cette migration."
            )


def _create_legacy_clubs() -> None:
    op.create_table(
        "clubs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("short_name", sa.String(length=60), nullable=True),
        sa.Column("country", sa.String(length=80), nullable=True),
        sa.Column("founded", sa.Integer(), nullable=True),
        sa.Column("address", sa.String(length=255), nullable=True),
        sa.Column("stadium", sa.String(length=120), nullable=True),
        sa.Column("website", sa.String(length=255), nullable=True),
        sa.Column("coach", sa.String(length=120), nullable=True),
        sa.Column("coach_nationality", sa.String(length=80), nullable=True),
        sa.Column("crest_url", sa.String(length=255), nullable=True),
        sa.Column("data_complete", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("last_updated", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "provider_id",
            name="uq_clubs_provider_provider_id",
        ),
    )


def _create_legacy_club_competitions() -> None:
    op.create_table(
        "club_competitions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("club_id", sa.Integer(), nullable=False),
        sa.Column("competition_code", sa.String(length=8), nullable=False),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "club_id",
            "competition_code",
            name="uq_club_competitions_club_competition",
        ),
    )
    op.create_index(
        "ix_club_competitions_club_id",
        "club_competitions",
        ["club_id"],
        unique=False,
    )
    op.create_index(
        "ix_club_competitions_competition_code",
        "club_competitions",
        ["competition_code"],
        unique=False,
    )


def _create_legacy_players() -> None:
    op.create_table(
        "players",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("position", sa.String(length=20), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("nationality", sa.String(length=80), nullable=True),
        sa.Column("club_id", sa.Integer(), nullable=True),
        sa.Column("last_updated", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "provider_id",
            name="uq_players_provider_provider_id",
        ),
    )
    op.create_index("ix_players_club_id", "players", ["club_id"], unique=False)


def upgrade() -> None:
    _ensure_tables_empty(("clubs", "club_competitions", "players"))

    op.drop_index("ix_players_club_id", table_name="players")
    op.drop_table("players")
    op.drop_index("ix_club_competitions_competition_code", table_name="club_competitions")
    op.drop_index("ix_club_competitions_club_id", table_name="club_competitions")
    op.drop_table("club_competitions")
    op.drop_table("clubs")

    op.create_table(
        "clubs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("short_name", sa.String(length=60), nullable=True),
        sa.Column("country", sa.String(length=80), nullable=True),
        sa.Column("founded", sa.Integer(), nullable=True),
        sa.Column("address", sa.String(length=255), nullable=True),
        sa.Column("stadium", sa.String(length=120), nullable=True),
        sa.Column("website", sa.String(length=255), nullable=True),
        sa.Column("coach", sa.String(length=120), nullable=True),
        sa.Column("coach_nationality", sa.String(length=80), nullable=True),
        sa.Column("tla", sa.String(length=10), nullable=True),
        sa.Column("colors", sa.String(length=100), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.Column("locked_fields", sa.JSON(), nullable=True),
        sa.Column("source", sa.String(length=50), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("data_complete", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("last_updated", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    _create_legacy_club_competitions()

    op.create_table(
        "players",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("club_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("position", sa.String(length=20), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("nationality", sa.String(length=80), nullable=True),
        sa.Column("shirt_number", sa.Integer(), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.Column("locked_fields", sa.JSON(), nullable=True),
        sa.Column("source", sa.String(length=50), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_updated", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_players_club_id", "players", ["club_id"], unique=False)

    op.create_table(
        "club_external_ids",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("club_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("provider_id", sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "provider_id",
            name="uq_club_external_ids_provider_provider_id",
        ),
        sa.UniqueConstraint(
            "club_id",
            "provider",
            name="uq_club_external_ids_club_id_provider",
        ),
    )
    op.create_index(
        "ix_club_external_ids_club_id",
        "club_external_ids",
        ["club_id"],
        unique=False,
    )

    op.create_table(
        "player_external_ids",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("player_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("provider_id", sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(["player_id"], ["players.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "provider_id",
            name="uq_player_external_ids_provider_provider_id",
        ),
        sa.UniqueConstraint(
            "player_id",
            "provider",
            name="uq_player_external_ids_player_id_provider",
        ),
    )
    op.create_index(
        "ix_player_external_ids_player_id",
        "player_external_ids",
        ["player_id"],
        unique=False,
    )


def downgrade() -> None:
    _ensure_tables_empty(
        (
            "clubs",
            "club_competitions",
            "players",
            "club_external_ids",
            "player_external_ids",
        )
    )

    op.drop_index("ix_player_external_ids_player_id", table_name="player_external_ids")
    op.drop_table("player_external_ids")
    op.drop_index("ix_club_external_ids_club_id", table_name="club_external_ids")
    op.drop_table("club_external_ids")
    op.drop_index("ix_players_club_id", table_name="players")
    op.drop_table("players")
    op.drop_index("ix_club_competitions_competition_code", table_name="club_competitions")
    op.drop_index("ix_club_competitions_club_id", table_name="club_competitions")
    op.drop_table("club_competitions")
    op.drop_table("clubs")

    _create_legacy_clubs()
    _create_legacy_club_competitions()
    _create_legacy_players()
