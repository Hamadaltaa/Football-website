"""Schéma compétitions, saisons, matchs et imports.

Revision ID: 0004_matches
Revises: 0003_clubs_flexible
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004_matches"
down_revision: str | None = "0003_clubs_flexible"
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


def _create_competitions() -> None:
    op.create_table(
        "competitions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("country", sa.String(length=80), nullable=True),
        sa.Column("source", sa.String(length=50), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.Column("locked_fields", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_updated", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_competitions_code"),
    )


def _create_seasons() -> None:
    op.create_table(
        "seasons",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("competition_id", sa.Integer(), nullable=False),
        sa.Column("start_year", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=True),
        sa.Column("source", sa.String(length=50), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.Column("locked_fields", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_updated", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["competition_id"],
            ["competitions.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "competition_id",
            "start_year",
            name="uq_seasons_competition_start_year",
        ),
    )


def _create_matches() -> None:
    op.create_table(
        "matches",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("season_id", sa.Integer(), nullable=False),
        sa.Column("home_club_id", sa.Integer(), nullable=False),
        sa.Column("away_club_id", sa.Integer(), nullable=False),
        sa.Column("match_date", sa.Date(), nullable=False),
        sa.Column("kickoff_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("home_score", sa.Integer(), nullable=True),
        sa.Column("away_score", sa.Integer(), nullable=True),
        sa.Column("home_ht_score", sa.Integer(), nullable=True),
        sa.Column("away_ht_score", sa.Integer(), nullable=True),
        sa.Column("home_penalties", sa.Integer(), nullable=True),
        sa.Column("away_penalties", sa.Integer(), nullable=True),
        sa.Column("matchday", sa.Integer(), nullable=True),
        sa.Column("venue", sa.String(length=255), nullable=True),
        sa.Column("source", sa.String(length=50), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.Column("locked_fields", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_updated", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["season_id"], ["seasons.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["home_club_id"], ["clubs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["away_club_id"], ["clubs.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "season_id",
            "home_club_id",
            "away_club_id",
            "match_date",
            name="uq_matches_season_clubs_date",
        ),
        sa.CheckConstraint(
            "home_club_id <> away_club_id",
            name="ck_matches_clubs_different",
        ),
        sa.CheckConstraint(
            "home_score >= 0",
            name="ck_matches_home_score_non_negative",
        ),
        sa.CheckConstraint(
            "away_score >= 0",
            name="ck_matches_away_score_non_negative",
        ),
        sa.CheckConstraint(
            "home_ht_score >= 0",
            name="ck_matches_home_ht_score_non_negative",
        ),
        sa.CheckConstraint(
            "away_ht_score >= 0",
            name="ck_matches_away_ht_score_non_negative",
        ),
        sa.CheckConstraint(
            "home_penalties >= 0",
            name="ck_matches_home_penalties_non_negative",
        ),
        sa.CheckConstraint(
            "away_penalties >= 0",
            name="ck_matches_away_penalties_non_negative",
        ),
    )
    op.create_index(
        "ix_matches_home_club_id",
        "matches",
        ["home_club_id"],
        unique=False,
    )
    op.create_index(
        "ix_matches_away_club_id",
        "matches",
        ["away_club_id"],
        unique=False,
    )
    op.create_index(
        "ix_matches_season_id_kickoff_utc",
        "matches",
        ["season_id", "kickoff_utc"],
        unique=False,
    )
    op.create_index(
        "ix_matches_match_date",
        "matches",
        ["match_date"],
        unique=False,
    )


def _create_match_team_stats() -> None:
    op.create_table(
        "match_team_stats",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("match_id", sa.Integer(), nullable=False),
        sa.Column("club_id", sa.Integer(), nullable=False),
        sa.Column("shots", sa.Integer(), nullable=True),
        sa.Column("shots_on_target", sa.Integer(), nullable=True),
        sa.Column("fouls", sa.Integer(), nullable=True),
        sa.Column("corners", sa.Integer(), nullable=True),
        sa.Column("yellow_cards", sa.Integer(), nullable=True),
        sa.Column("red_cards", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=50), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.Column("locked_fields", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_updated", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["match_id"], ["matches.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["club_id"], ["clubs.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "match_id",
            "club_id",
            name="uq_match_team_stats_match_club",
        ),
        sa.CheckConstraint(
            "shots >= 0",
            name="ck_match_team_stats_shots_non_negative",
        ),
        sa.CheckConstraint(
            "shots_on_target >= 0",
            name="ck_match_team_stats_shots_on_target_non_negative",
        ),
        sa.CheckConstraint(
            "fouls >= 0",
            name="ck_match_team_stats_fouls_non_negative",
        ),
        sa.CheckConstraint(
            "corners >= 0",
            name="ck_match_team_stats_corners_non_negative",
        ),
        sa.CheckConstraint(
            "yellow_cards >= 0",
            name="ck_match_team_stats_yellow_cards_non_negative",
        ),
        sa.CheckConstraint(
            "red_cards >= 0",
            name="ck_match_team_stats_red_cards_non_negative",
        ),
    )
    op.create_index(
        "ix_match_team_stats_club_id",
        "match_team_stats",
        ["club_id"],
        unique=False,
    )


def _create_match_external_ids() -> None:
    op.create_table(
        "match_external_ids",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("match_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("provider_id", sa.String(length=200), nullable=False),
        sa.ForeignKeyConstraint(["match_id"], ["matches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "provider_id",
            name="uq_match_external_ids_provider_provider_id",
        ),
        sa.UniqueConstraint(
            "match_id",
            "provider",
            name="uq_match_external_ids_match_id_provider",
        ),
    )


def _create_import_runs() -> None:
    op.create_table(
        "import_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rows_total", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("rows_accepted", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("rows_rejected", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("report", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )


def upgrade() -> None:
    _create_competitions()
    _create_seasons()
    _create_matches()
    _create_match_team_stats()
    _create_match_external_ids()
    _create_import_runs()


def downgrade() -> None:
    _ensure_tables_empty(
        (
            "competitions",
            "seasons",
            "matches",
            "match_team_stats",
            "match_external_ids",
            "import_runs",
        )
    )

    op.drop_table("import_runs")
    op.drop_table("match_external_ids")
    op.drop_index("ix_match_team_stats_club_id", table_name="match_team_stats")
    op.drop_table("match_team_stats")
    op.drop_index("ix_matches_match_date", table_name="matches")
    op.drop_index("ix_matches_season_id_kickoff_utc", table_name="matches")
    op.drop_index("ix_matches_away_club_id", table_name="matches")
    op.drop_index("ix_matches_home_club_id", table_name="matches")
    op.drop_table("matches")
    op.drop_table("seasons")
    op.drop_table("competitions")
