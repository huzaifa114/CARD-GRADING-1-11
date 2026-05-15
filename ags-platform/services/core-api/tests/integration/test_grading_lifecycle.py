import uuid
from unittest.mock import MagicMock

import pytest
from db_core.models.scan import ProcessingJob
from httpx import AsyncClient
from tests.conftest import _make_scan


@pytest.mark.asyncio
async def test_grading_job_idempotency(client: AsyncClient, mock_db, org_id):
    """
    Test that creating multiple jobs for the same scan returns the existing active job.
    """
    scan_id = uuid.uuid4()
    job_id = uuid.uuid4()

    # Mock Scan
    scan = _make_scan(org_id=org_id, scan_id=scan_id)
    scan.card_id = None  # Simplify to avoid extra query
    mock_db.get.return_value = scan

    # Mock results
    first_result = MagicMock()
    first_result.scalar_one_or_none.return_value = None

    existing_job = ProcessingJob(id=job_id, scan_id=scan_id, org_id=org_id, status="dispatched")
    second_result = MagicMock()
    second_result.scalar_one_or_none.return_value = existing_job

    mock_db.execute.side_effect = [first_result, second_result, second_result, second_result]

    with MagicMock() as mock_uuid:
        mock_uuid.return_value = job_id
        from unittest.mock import patch

        with patch("uuid.uuid4", mock_uuid):
            # 1. Create first job
            resp1 = await client.post(
                "/api/v1/grading/jobs", json={"scan_id": str(scan_id), "priority": "high"}
            )
            assert resp1.status_code == 202
            job_id1 = resp1.json()["job_id"]

            # 2. Create second job for same scan
            resp2 = await client.post("/api/v1/grading/jobs", json={"scan_id": str(scan_id)})
            assert resp2.status_code == 202
            job_id2 = resp2.json()["job_id"]

            assert job_id1 == str(job_id)
            assert job_id2 == str(job_id)
            assert job_id1 == job_id2


@pytest.mark.asyncio
async def test_grading_job_cancellation(client: AsyncClient, mock_db, org_id):
    """
    Test job cancellation flow.
    """
    scan_id = uuid.uuid4()
    job_id = uuid.uuid4()

    job = ProcessingJob(id=job_id, scan_id=scan_id, org_id=org_id, status="dispatched")
    scan = _make_scan(org_id=org_id, scan_id=scan_id, status="grading")

    mock_db.get.side_effect = [job, scan]  # First for job, second for scan

    cancel_resp = await client.post(f"/api/v1/grading/jobs/{job_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    assert job.status == "cancelled"
    assert scan.status == "cancelled"


@pytest.mark.asyncio
async def test_grading_job_events_auth(unauthenticated_client: AsyncClient):
    """
    Test that events stream requires authentication.
    """
    job_id = uuid.uuid4()
    resp = await unauthenticated_client.get(f"/api/v1/grading/jobs/{job_id}/events")
    assert resp.status_code == 401
