"""Alembic environment — loads DATABASE_URL from environment."""
from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig

from alembic import context

# Import ALL models so Alembic autogenerate detects them
from db_core.base import Base
from db_core.models.auth import (  # noqa: F401
    ApiKey,
    Client,
    Dealer,
    Organization,
    RefreshToken,
    ServiceToken,
    User,
)
from db_core.models.mlops import (  # noqa: F401
    AuditLog,
    Dataset,
    ModelRegistry,
    TrainingRun,
)
from db_core.models.scan import (  # noqa: F401
    AiDetection,
    Card,
    CardIdentity,
    GradingResult,
    MetadataImportJob,
    ProcessingJob,
    Report,
    ReviewSession,
    Scan,
    Submission,
)
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Load DATABASE_URL from environment (never hardcode)
DATABASE_URL = os.environ.get("DATABASE_URL") or config.get_main_option("sqlalchemy.url")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is not set")


def run_migrations_offline() -> None:
    context.configure(
        url=DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        version_table="ags_platform_version",
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:  # type: ignore[no-untyped-def]
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        transaction_per_migration=True,
        version_table="ags_platform_version",
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(
        DATABASE_URL,
        poolclass=pool.NullPool,
        connect_args={"server_settings": {"lock_timeout": "4000", "statement_timeout": "60000"}},
    )
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
