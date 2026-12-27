"""Accès base de données Pitchside (SQLAlchemy synchrone).

Le moteur est créé paresseusement au démarrage de l'application (lifespan)
afin de ne lire DATABASE_URL qu'à ce moment-là.
"""

from __future__ import annotations

import logging
import os
import threading
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Iterator

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
    event,
    false,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker, validates
from sqlalchemy.pool import StaticPool

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    @validates("email")
    def _normalize_email(self, _key: str, value: str) -> str:
        if not isinstance(value, str):
            return value
        return value.strip().lower()


class UserFavorite(Base):
    __tablename__ = "user_favorites"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "ref", name="uq_user_favorites_user_kind_ref"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        index=True,
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    ref: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class Club(Base):
    __tablename__ = "clubs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    founded: Mapped[int | None] = mapped_column(Integer, nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stadium: Mapped[str | None] = mapped_column(String(120), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    coach: Mapped[str | None] = mapped_column(String(120), nullable=True)
    coach_nationality: Mapped[str | None] = mapped_column(String(80), nullable=True)
    tla: Mapped[str | None] = mapped_column(String(10), nullable=True)
    colors: Mapped[str | None] = mapped_column(String(100), nullable=True)
    extra: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)
    locked_fields: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    source: Mapped[str | None] = mapped_column(String(50), nullable=True)
    fetched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    data_complete: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    competitions: Mapped[list["ClubCompetition"]] = relationship(
        "ClubCompetition",
        back_populates="club",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    players: Mapped[list["Player"]] = relationship(
        "Player",
        back_populates="club",
        passive_deletes=True,
    )


class ClubCompetition(Base):
    __tablename__ = "club_competitions"
    __table_args__ = (
        UniqueConstraint(
            "club_id",
            "competition_code",
            name="uq_club_competitions_club_competition",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    club_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("clubs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    competition_code: Mapped[str] = mapped_column(String(8), nullable=False, index=True)

    club: Mapped["Club"] = relationship("Club", back_populates="competitions")


class Player(Base):
    __tablename__ = "players"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    club_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("clubs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    position: Mapped[str | None] = mapped_column(String(20), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    nationality: Mapped[str | None] = mapped_column(String(80), nullable=True)
    shirt_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extra: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)
    locked_fields: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    source: Mapped[str | None] = mapped_column(String(50), nullable=True)
    fetched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    club: Mapped["Club | None"] = relationship("Club", back_populates="players")


class ClubExternalId(Base):
    __tablename__ = "club_external_ids"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "provider_id",
            name="uq_club_external_ids_provider_provider_id",
        ),
        UniqueConstraint(
            "club_id",
            "provider",
            name="uq_club_external_ids_club_id_provider",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    club_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("clubs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(100), nullable=False)


class PlayerExternalId(Base):
    __tablename__ = "player_external_ids"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "provider_id",
            name="uq_player_external_ids_provider_provider_id",
        ),
        UniqueConstraint(
            "player_id",
            "provider",
            name="uq_player_external_ids_player_id_provider",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    player_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("players.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(100), nullable=False)


class Competition(Base):
    __tablename__ = "competitions"
    __table_args__ = (
        UniqueConstraint("code", name="uq_competitions_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    source: Mapped[str | None] = mapped_column(String(50), nullable=True)
    extra: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)
    locked_fields: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class Season(Base):
    __tablename__ = "seasons"
    __table_args__ = (
        UniqueConstraint(
            "competition_id",
            "start_year",
            name="uq_seasons_competition_start_year",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    competition_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("competitions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    start_year: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source: Mapped[str | None] = mapped_column(String(50), nullable=True)
    extra: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)
    locked_fields: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (
        UniqueConstraint(
            "season_id",
            "home_club_id",
            "away_club_id",
            "match_date",
            name="uq_matches_season_clubs_date",
        ),
        CheckConstraint(
            "home_club_id <> away_club_id",
            name="ck_matches_clubs_different",
        ),
        CheckConstraint("home_score >= 0", name="ck_matches_home_score_non_negative"),
        CheckConstraint("away_score >= 0", name="ck_matches_away_score_non_negative"),
        CheckConstraint(
            "home_ht_score >= 0",
            name="ck_matches_home_ht_score_non_negative",
        ),
        CheckConstraint(
            "away_ht_score >= 0",
            name="ck_matches_away_ht_score_non_negative",
        ),
        CheckConstraint(
            "home_penalties >= 0",
            name="ck_matches_home_penalties_non_negative",
        ),
        CheckConstraint(
            "away_penalties >= 0",
            name="ck_matches_away_penalties_non_negative",
        ),
        Index("ix_matches_season_id_kickoff_utc", "season_id", "kickoff_utc"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    season_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("seasons.id", ondelete="RESTRICT"),
        nullable=False,
    )
    home_club_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("clubs.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    away_club_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("clubs.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    # Date UTC du coup d'envoi ; si kickoff_utc est inconnu, date fournie par la source.
    match_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    # Toujours en UTC.
    kickoff_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    # Prolongation incluse, tirs au but exclus (ceux-ci vont dans
    # home_penalties / away_penalties).
    home_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    away_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    home_ht_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    away_ht_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    home_penalties: Mapped[int | None] = mapped_column(Integer, nullable=True)
    away_penalties: Mapped[int | None] = mapped_column(Integer, nullable=True)
    matchday: Mapped[int | None] = mapped_column(Integer, nullable=True)
    venue: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source: Mapped[str | None] = mapped_column(String(50), nullable=True)
    extra: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)
    locked_fields: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class MatchTeamStats(Base):
    __tablename__ = "match_team_stats"
    __table_args__ = (
        UniqueConstraint(
            "match_id",
            "club_id",
            name="uq_match_team_stats_match_club",
        ),
        CheckConstraint(
            "shots >= 0",
            name="ck_match_team_stats_shots_non_negative",
        ),
        CheckConstraint(
            "shots_on_target >= 0",
            name="ck_match_team_stats_shots_on_target_non_negative",
        ),
        CheckConstraint(
            "fouls >= 0",
            name="ck_match_team_stats_fouls_non_negative",
        ),
        CheckConstraint(
            "corners >= 0",
            name="ck_match_team_stats_corners_non_negative",
        ),
        CheckConstraint(
            "yellow_cards >= 0",
            name="ck_match_team_stats_yellow_cards_non_negative",
        ),
        CheckConstraint(
            "red_cards >= 0",
            name="ck_match_team_stats_red_cards_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("matches.id", ondelete="CASCADE"),
        nullable=False,
    )
    club_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("clubs.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    shots: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shots_on_target: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fouls: Mapped[int | None] = mapped_column(Integer, nullable=True)
    corners: Mapped[int | None] = mapped_column(Integer, nullable=True)
    yellow_cards: Mapped[int | None] = mapped_column(Integer, nullable=True)
    red_cards: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str | None] = mapped_column(String(50), nullable=True)
    extra: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)
    locked_fields: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class MatchExternalId(Base):
    __tablename__ = "match_external_ids"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "provider_id",
            name="uq_match_external_ids_provider_provider_id",
        ),
        UniqueConstraint(
            "match_id",
            "provider",
            name="uq_match_external_ids_match_id_provider",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("matches.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(200), nullable=False)


class ImportRun(Base):
    __tablename__ = "import_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    rows_total: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    rows_accepted: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    rows_rejected: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)


_engine_lock = threading.Lock()
_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _normalize_database_url(database_url: str) -> str:
    lowered = database_url.lower()
    if lowered.startswith("postgres://"):
        return "postgresql+psycopg://" + database_url[len("postgres://"):]
    if lowered.startswith("postgresql://"):
        return "postgresql+psycopg://" + database_url[len("postgresql://"):]
    return database_url


def _resolve_database_url() -> str:
    database_url = (os.getenv("DATABASE_URL") or "").strip()
    app_env = (os.getenv("APP_ENV") or "production").strip().lower()
    if not database_url:
        if app_env in {"test", "development"}:
            return "sqlite:///./dev.db"
        raise RuntimeError(
            "La variable DATABASE_URL est absente (obligatoire hors development/test)."
        )
    return _normalize_database_url(database_url)


def get_database_url() -> str:
    """Retourne l'URL de base résolue pour l'application.

    Réutilise exactement ``_resolve_database_url()`` : lecture de
    ``DATABASE_URL``, repli sur ``sqlite:///./dev.db`` en
    development/test, et conversion des préfixes ``postgres://`` /
    ``postgresql://`` vers ``postgresql+psycopg://``.
    """
    return _resolve_database_url()


def get_migration_database_url() -> str:
    """Retourne l'URL de base résolue pour les migrations Alembic.

    Ordre de priorité :

    1. ``MIGRATION_DATABASE_URL`` si définie et non vide (après
       ``.strip()``) : connexion directe, sans pooler ;
    2. sinon ``DATABASE_URL`` si définie et non vide ;
    3. sinon la logique de ``_resolve_database_url()`` (repli
       ``sqlite:///./dev.db`` en development/test, ``RuntimeError`` sinon).

    Applique la même normalisation que l'application : préfixes
    ``postgres://`` / ``postgresql://`` (insensible à la casse) convertis
    en ``postgresql+psycopg://``. L'URL n'est jamais journalisée.
    """
    migration_url = (os.getenv("MIGRATION_DATABASE_URL") or "").strip()
    if migration_url:
        return _normalize_database_url(migration_url)
    database_url = (os.getenv("DATABASE_URL") or "").strip()
    if database_url:
        return _normalize_database_url(database_url)
    return _resolve_database_url()


def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def _create_engine_from_env() -> Engine:
    url = _resolve_database_url()
    kwargs: dict[str, object] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url or url in {"sqlite://", "sqlite:"}:
            kwargs["poolclass"] = StaticPool
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


def get_engine() -> Engine:
    global _engine, _session_factory
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                engine = _create_engine_from_env()
                factory = sessionmaker(
                    bind=engine,
                    class_=Session,
                    autoflush=False,
                    expire_on_commit=False,
                )
                _engine = engine
                _session_factory = factory
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    get_engine()
    with _engine_lock:
        if _session_factory is None:  # pragma: no cover - garde-fou
            raise RuntimeError("Fabrique de sessions non initialisée.")
        return _session_factory


@contextmanager
def session_scope() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _auto_create_tables_enabled() -> bool:
    return os.getenv("AUTO_CREATE_TABLES", "").strip().lower() in {"1", "true", "yes"}


# Règle : create_all n'est exécuté qu'en SQLite (dev/tests) ou si AUTO_CREATE_TABLES
# vaut 1/true/yes. Sur une base gérée (ex. PostgreSQL), le schéma est géré par
# Alembic et create_all est ignoré.
def init_db() -> None:
    engine = get_engine()
    if engine.dialect.name == "sqlite" or _auto_create_tables_enabled():
        Base.metadata.create_all(bind=engine)
    else:
        logger.info(
            "Schéma géré par Alembic (dialecte %s) : create_all ignoré.",
            engine.dialect.name,
        )


def dispose_engine() -> None:
    global _engine, _session_factory
    with _engine_lock:
        engine = _engine
        _engine = None
        _session_factory = None
    if engine is not None:
        engine.dispose()

