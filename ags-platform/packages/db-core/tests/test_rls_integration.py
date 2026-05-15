"""
Optional DB-level RLS integration tests.
Fix #3: Requires a real PostgreSQL instance.

These tests are skipped unless RLS_INTEGRATION_TEST_DB_URL is set:
    export RLS_INTEGRATION_TEST_DB_URL="postgresql+asyncpg://ags:ags_dev_pass@localhost:5432/ags_test"
    pytest packages/db-core/tests/test_rls_integration.py -v

Tests verify:
    - SET LOCAL app.current_org_id returns only org_a rows
    - org_b rows are hidden under org_a context
    - Missing app.current_org_id returns zero rows (not a crash)
"""

from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

RLS_DB_URL = os.environ.get("RLS_INTEGRATION_TEST_DB_URL")
pytestmark = pytest.mark.skipif(
    not RLS_DB_URL,
    reason="RLS_INTEGRATION_TEST_DB_URL not set — skipping DB integration tests",
)


@pytest_asyncio.fixture(scope="module")
async def engine():
    eng = create_async_engine(RLS_DB_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture(scope="module")
async def session_factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture
async def test_orgs(session_factory):
    """
    Insert two orgs and one scan each, then clean up after the test.
    Returns (org_a_id, org_b_id, scan_a_id, scan_b_id).
    """
    org_a = uuid.uuid4()
    org_b = uuid.uuid4()
    scan_a = uuid.uuid4()
    scan_b = uuid.uuid4()

    async with session_factory() as session:
        # Bypass RLS as internal svc to insert fixture data
        await session.execute(text("SET LOCAL ROLE ags_internal_svc"))
        await session.execute(
            text("INSERT INTO organizations(id, name) VALUES (:id, :name)"),
            [{"id": str(org_a), "name": "Org A"}, {"id": str(org_b), "name": "Org B"}],
        )
        await session.execute(
            text(
                "INSERT INTO scans(id, org_id, checksum, raw_s3_uri) "
                "VALUES (:id, :org_id, :checksum, :uri)"
            ),
            [
                {"id": str(scan_a), "org_id": str(org_a), "checksum": "aaa", "uri": "s3://a/scan"},
                {"id": str(scan_b), "org_id": str(org_b), "checksum": "bbb", "uri": "s3://b/scan"},
            ],
        )
        await session.commit()

    yield org_a, org_b, scan_a, scan_b

    # Cleanup
    async with session_factory() as session:
        await session.execute(text("SET LOCAL ROLE ags_internal_svc"))
        await session.execute(
            text("DELETE FROM scans WHERE id IN (:a, :b)"), {"a": str(scan_a), "b": str(scan_b)}
        )
        await session.execute(
            text("DELETE FROM organizations WHERE id IN (:a, :b)"),
            {"a": str(org_a), "b": str(org_b)},
        )
        await session.commit()


@pytest.mark.asyncio
async def test_rls_org_a_sees_only_own_scans(session_factory, test_orgs):
    """SET LOCAL app.current_org_id = org_a returns only org_a rows."""
    org_a, org_b, scan_a, scan_b = test_orgs

    async with session_factory() as session:
        await session.execute(
            text("SET LOCAL app.current_org_id = :oid"),
            {"oid": str(org_a)},
        )
        result = await session.execute(text("SELECT id FROM scans"))
        ids = {row[0] for row in result.fetchall()}

    assert str(scan_a) in ids, "org_a scan must be visible to org_a"
    assert str(scan_b) not in ids, "org_b scan must NOT be visible to org_a"


@pytest.mark.asyncio
async def test_rls_org_b_sees_only_own_scans(session_factory, test_orgs):
    """SET LOCAL app.current_org_id = org_b hides org_a rows."""
    org_a, org_b, scan_a, scan_b = test_orgs

    async with session_factory() as session:
        await session.execute(
            text("SET LOCAL app.current_org_id = :oid"),
            {"oid": str(org_b)},
        )
        result = await session.execute(text("SELECT id FROM scans"))
        ids = {row[0] for row in result.fetchall()}

    assert str(scan_b) in ids, "org_b scan must be visible to org_b"
    assert str(scan_a) not in ids, "org_a scan must NOT be visible to org_b"


@pytest.mark.asyncio
async def test_rls_missing_setting_returns_zero_rows_not_crash(session_factory, test_orgs):
    """
    Fix #6 (RLS safe): If app.current_org_id is not set,
    current_setting('app.current_org_id', true) returns NULL.
    The policy evaluates to FALSE, returning 0 rows — not an exception.
    """
    async with session_factory() as session:
        # Ensure the setting is NOT set (fresh transaction)
        result = await session.execute(text("SELECT id FROM scans"))
        rows = result.fetchall()

    # Must return 0 rows — not raise an exception
    assert isinstance(rows, list), "Query must succeed without crashing"
    assert len(rows) == 0, (
        f"Missing app.current_org_id must return 0 rows (RLS policy blocks all), got {len(rows)}"
    )
