"""Schéma clubs, compétitions de clubs et joueurs.

Revision ID: 0002_clubs_players
Revises: 0001_baseline
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_clubs_players"
down_revision: str | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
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


def downgrade() -> None:
    op.drop_index("ix_players_club_id", table_name="players")
    op.drop_table("players")
    op.drop_index("ix_club_competitions_competition_code", table_name="club_competitions")
    op.drop_index("ix_club_competitions_club_id", table_name="club_competitions")
    op.drop_table("club_competitions")
    op.drop_table("clubs")
