"""Alembic runs as knowledgeos_owner through MIGRATION_DATABASE_URL, never as the app role."""

import asyncio

from alembic import context
from knowledgeos_common.settings import (
    CommonSettings,
    ConfigError,
    exit_config_error,
    load_settings,
)
from knowledgeos_db import create_engine
from knowledgeos_db.models import Base
from pydantic import SecretStr
from sqlalchemy import Connection


class MigrationSettings(CommonSettings):
    migration_database_url: SecretStr


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def main() -> None:
    try:
        settings = load_settings(MigrationSettings)
    except ConfigError as exc:
        exit_config_error(exc)
    engine = create_engine(settings.migration_database_url.get_secret_value(), pool_size=1)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline mode is not supported: run migrations against a database")
asyncio.run(main())
