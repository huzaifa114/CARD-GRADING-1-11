from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager, contextmanager
from typing import Any, Optional

from sqlalchemy import create_engine as _create_sync_engine
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker


def create_engine(
    database_url: str,
    pool_size: int = 10,
    max_overflow: int = 20,
):
    return create_async_engine(
        database_url,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,
        echo=False,
    )


def create_session_factory(engine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )


def inject_rls_context(
    session: AsyncSession,
    org_id: Optional[str],
    dealer_id: Optional[str] = None,
    client_id: Optional[str] = None,
) -> None:
    """Store tenant IDs in session.info for downstream RLS context injection."""
    if org_id:
        session.info["org_id"] = str(org_id)
    if dealer_id:
        session.info["dealer_id"] = str(dealer_id)
    if client_id:
        session.info["client_id"] = str(client_id)


async def set_rls_org_context(
    connection: AsyncConnection,
    org_id: str,
    dealer_id: Optional[str] = None,
    client_id: Optional[str] = None,
) -> None:
    """
    Set PostgreSQL session variables for hierarchical RLS.
    """
    await connection.execute(
        text("SELECT set_config('app.current_org_id', :org_id, true)"),
        {"org_id": org_id},
    )
    if dealer_id:
        await connection.execute(
            text("SELECT set_config('app.current_dealer_id', :dealer_id, true)"),
            {"dealer_id": dealer_id},
        )
    if client_id:
        await connection.execute(
            text("SELECT set_config('app.current_client_id', :client_id, true)"),
            {"client_id": client_id},
        )


@asynccontextmanager
async def tenant_session(
    session_factory: async_sessionmaker[AsyncSession],
    org_id: str,
    **kwargs: Any,
) -> AsyncGenerator[AsyncSession, None]:
    """
    Async context manager yielding a session with RLS org context pre-set.

    Usage:
        async with tenant_session(factory, str(org_id)) as session:
            ...
    """
    async with session_factory() as session:
        session.info["org_id"] = str(org_id)
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org_id, true)"),
            {"org_id": org_id},
        )
        if kwargs.get("dealer_id"):
            session.info["dealer_id"] = str(kwargs["dealer_id"])
            await session.execute(
                text("SELECT set_config('app.current_dealer_id', :dealer_id, true)"),
                {"dealer_id": str(kwargs["dealer_id"])},
            )
        if kwargs.get("client_id"):
            session.info["client_id"] = str(kwargs["client_id"])
            await session.execute(
                text("SELECT set_config('app.current_client_id', :client_id, true)"),
                {"client_id": str(kwargs["client_id"])},
            )
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_db_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncSession, None]:
    """Standard session generator used by FastAPI get_db dependency."""
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


# ── Sync session utilities for Celery workers (psycopg2) ──────


def create_sync_engine(
    database_url: str,
    pool_size: int = 5,
    max_overflow: int = 10,
) -> Any:
    """
    Create a synchronous SQLAlchemy engine for use in Celery workers.
    Requires psycopg2 driver: postgresql+psycopg2://...
    """
    return _create_sync_engine(
        database_url,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,
        echo=False,
    )


def create_sync_session_factory(engine: object) -> sessionmaker:  # type: ignore[type-arg]
    """Create a synchronous session factory for Celery workers."""
    return sessionmaker(
        bind=engine,
        class_=Session,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )


@contextmanager
def sync_tenant_session(
    session_factory: sessionmaker,  # type: ignore[type-arg]
    org_id: str,
    **kwargs: Any,
) -> Generator[Session, None, None]:
    """
    Synchronous context manager yielding a session with RLS org context.
    Used exclusively by Celery worker tasks (psycopg2 driver).

    Usage:
        with sync_tenant_session(factory, str(org_id)) as session:
            ...
    """
    session: Session = session_factory()
    try:
        session.execute(
            text("SELECT set_config('app.current_org_id', :org_id, true)"),
            {"org_id": org_id},
        )
        if kwargs.get("dealer_id"):
            session.execute(
                text("SELECT set_config('app.current_dealer_id', :dealer_id, true)"),
                {"dealer_id": str(kwargs["dealer_id"])},
            )
        if kwargs.get("client_id"):
            session.execute(
                text("SELECT set_config('app.current_client_id', :client_id, true)"),
                {"client_id": str(kwargs["client_id"])},
            )
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
