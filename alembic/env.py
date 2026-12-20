"""Environnement Alembic pour Pitchside.

L'URL de la base provient uniquement de `db.get_migration_database_url()`, qui
résout dans cet ordre : `MIGRATION_DATABASE_URL` (connexion directe, sans
pooler) > `DATABASE_URL` (repli) > logique de `db.py` (repli
`sqlite:///./dev.db` en development/test, erreur sinon). Elle n'est jamais
lue depuis `alembic.ini` ni journalisée.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import db

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = db.Base.metadata


def run_migrations_offline() -> None:
    """Mode hors ligne : génère le SQL sans se connecter à la base."""
    url = db.get_migration_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_as_batch=url.lower().startswith("sqlite"),
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Mode en ligne : se connecte à la base et applique les migrations."""
    connectable = create_engine(db.get_migration_database_url(), poolclass=pool.NullPool)

    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                render_as_batch=connection.dialect.name == "sqlite",
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
