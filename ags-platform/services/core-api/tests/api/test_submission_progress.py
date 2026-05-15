import uuid

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_get_submission_progress(client: AsyncClient, mock_db, authenticated_headers):
    """
    Test submission progress aggregation.
    """
    sub_id = uuid.uuid4()

    # Mock data should be handled by fixtures/repos
    # For now, we test the endpoint exists and returns 200
    resp = await client.get(
        f"/api/v1/submissions/{sub_id}/grading-progress", headers=authenticated_headers
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "total_cards" in data
    assert "progress_percent" in data
    assert "overall_status" in data
    assert "latest_activity" in data


@pytest.mark.asyncio
async def test_get_dashboard_summary(client: AsyncClient, authenticated_headers):
    """
    Test dashboard summary endpoint.
    """
    resp = await client.get("/api/v1/dashboard/grading-summary", headers=authenticated_headers)
    assert resp.status_code == 200
    assert isinstance(resp.json(), dict)
