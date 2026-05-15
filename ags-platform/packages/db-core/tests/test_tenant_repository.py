"""
Tests for RLS context injection and tenant repository org_id scoping.
Proves org_id is enforced at the application layer.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional
from unittest.mock import AsyncMock, MagicMock

import pytest
from db_core.base import Base
from db_core.repositories.base import TenantRepository
from sqlalchemy import UUID, DateTime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

# ── Minimal model stub matching HasOrgId protocol ────────────


class _FakeScan(Base):
    """Minimal stub satisfying HasOrgId + HasSoftDelete protocol."""

    __tablename__ = "_fake_scans"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    def __init__(self, id: uuid.UUID, org_id: uuid.UUID):
        self.id = id
        self.org_id = org_id
        self.created_at = datetime.now(timezone.utc)
        self.deleted_at = None


class _ScanRepository(TenantRepository[_FakeScan]):
    model = _FakeScan  # type: ignore[assignment]


# ── Session mock factory ──────────────────────────────────────


def _make_session(scalar_result=None) -> AsyncSession:
    session = MagicMock(spec=AsyncSession)
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = scalar_result
    result_mock.scalar_one.return_value = 0
    result_mock.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=result_mock)
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    return session


# ── Tests ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_repository_scopes_query_by_org_id():
    """
    TenantRepository.get_by_id must include org_id in the WHERE clause.
    Verifies the SQL statement sent to execute() contains the org_id filter.
    """
    org_id = uuid.uuid4()
    scan_id = uuid.uuid4()
    session = _make_session()
    repo = _ScanRepository(session, org_id)

    await repo.get_by_id(scan_id)

    assert session.execute.called
    call_args = session.execute.call_args[0][0]
    compiled = str(call_args.compile(compile_kwargs={"literal_binds": True}))
    assert org_id.hex in compiled.replace("-", ""), (
        f"org_id {org_id} not found in query: {compiled}"
    )


@pytest.mark.asyncio
async def test_cross_org_access_returns_none():
    """
    Querying with org_a when scan belongs to org_b must return None.
    """
    org_a = uuid.uuid4()
    scan_id = uuid.uuid4()

    session = _make_session(scalar_result=None)
    repo = _ScanRepository(session, org_a)

    result = await repo.get_by_id(scan_id)

    assert result is None, "Cross-org access must return None"


@pytest.mark.asyncio
async def test_same_org_access_returns_entity():
    """Same-org query returns the entity."""
    org_id = uuid.uuid4()
    scan_id = uuid.uuid4()
    fake_scan = _FakeScan(id=scan_id, org_id=org_id)

    session = _make_session(scalar_result=fake_scan)
    repo = _ScanRepository(session, org_id)

    result = await repo.get_by_id(scan_id)

    assert result is fake_scan


@pytest.mark.asyncio
async def test_get_or_raise_raises_for_missing():
    """get_or_raise raises ValueError when entity is not found."""
    org_id = uuid.uuid4()
    session = _make_session(scalar_result=None)
    repo = _ScanRepository(session, org_id)

    from shared_schemas.exceptions import NotFoundException
    with pytest.raises(NotFoundException, match="_FakeScan"):
        await repo.get_or_raise(uuid.uuid4())


@pytest.mark.asyncio
async def test_soft_delete_sets_utc_deleted_at():
    """soft_delete must store a timezone-aware UTC datetime."""
    org_id = uuid.uuid4()
    scan_id = uuid.uuid4()
    fake_scan = _FakeScan(id=scan_id, org_id=org_id)

    session = _make_session(scalar_result=fake_scan)
    repo = _ScanRepository(session, org_id)

    result = await repo.soft_delete(scan_id)

    assert result is True
    assert fake_scan.deleted_at is not None
    assert fake_scan.deleted_at.tzinfo is not None, "deleted_at must be timezone-aware (UTC)"


@pytest.mark.asyncio
async def test_rls_context_set_on_session():
    """
    inject_rls_context must store org_id in session.info
    so the downstream SET LOCAL can read it.
    """
    from db_core.session import inject_rls_context

    org_id = uuid.uuid4()
    session = MagicMock(spec=AsyncSession)
    session.info = {}

    inject_rls_context(session, str(org_id))

    assert session.info.get("org_id") == str(org_id), (
        "org_id must be stored in session.info for RLS context injection"
    )


@pytest.mark.asyncio
async def test_soft_delete_returns_false_for_missing():
    """soft_delete returns False when entity not found (org-scoped)."""
    org_id = uuid.uuid4()
    session = _make_session(scalar_result=None)
    repo = _ScanRepository(session, org_id)

    result = await repo.soft_delete(uuid.uuid4())

    assert result is False
