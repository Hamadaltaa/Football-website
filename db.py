"""Accès base de données Pitchside (SQLAlchemy synchrone).

Le moteur est créé paresseusement au démarrage de l'application (lifespan)
afin de ne lire DATABASE_URL qu'à ce moment-là.
"""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker, validates
from sqlalchemy.pool import StaticPool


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


def _create_engine_from_env() -> Engine:
    url = _resolve_database_url()
    kwargs: dict[str, object] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url or url in {"sqlite://", "sqlite:"}:
            kwargs["poolclass"] = StaticPool
    return create_engine(url, **kwargs)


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


def init_db() -> None:
    engine = get_engine()
    Base.metadata.create_all(bind=engine)


def dispose_engine() -> None:
    global _engine, _session_factory
    with _engine_lock:
        engine = _engine
        _engine = None
        _session_factory = None
    if engine is not None:
        engine.dispose()
