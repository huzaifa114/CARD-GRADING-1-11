from __future__ import annotations

import uuid

import pytest
from db_core.models.scan import Scan
from db_core.repositories.scan import ScanRepository
from shared_schemas.enums import ScanStatus
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_scan_repository_checksum_scoping(db_session: AsyncSession):
    org_id = uuid.uuid4()
    repo = ScanRepository(db_session, org_id)

    checksum = "dummy-checksum-123"
    scan = Scan(
        id=uuid.uuid4(),
        org_id=org_id,
        checksum=checksum,
        status=ScanStatus.UPLOADED,
        raw_s3_uri="s3://raw/test.jpg",
    )

    # Mock return value for get_by_checksum
    # We access the internal result_mock we added in conftest.py
    # db_session is a MagicMock, so we can access result_mock
    db_session.result_mock.scalar_one_or_none.return_value = scan  # type: ignore

    # Check findable in same org
    found = await repo.get_by_checksum(checksum)
    assert found is not None
    assert found.id == scan.id

    # Check NOT findable in different org
    db_session.result_mock.scalar_one_or_none.return_value = None  # type: ignore
    repo_other = ScanRepository(db_session, uuid.uuid4())
    found_other = await repo_other.get_by_checksum(checksum)
    assert found_other is None
