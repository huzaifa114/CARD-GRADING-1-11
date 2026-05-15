import uuid
from unittest.mock import MagicMock

import pytest
from httpx import AsyncClient


@pytest.fixture
def mock_scan_id():
    return str(uuid.uuid4())


@pytest.mark.asyncio
async def test_generate_report_api(
    client: AsyncClient, authenticated_headers, mock_scan_id, mock_db
):
    """Test report generation trigger."""
    from db_core.models.scan import Scan

    scan = Scan(id=uuid.UUID(mock_scan_id), status="completed", org_id=uuid.uuid4())

    mock_res = MagicMock()
    mock_res.scalar_one_or_none.return_value = scan
    mock_db.execute.return_value = mock_res

    response = await client.post(
        "/api/v1/reports/generate",
        json={"scan_id": mock_scan_id, "report_type": "grading_certificate"},
        headers=authenticated_headers,
    )
    assert response.status_code == 202
    assert response.json()["status"] == "queued"


@pytest.mark.asyncio
async def test_export_csv_api(client: AsyncClient, authenticated_headers):
    """Test CSV export job initiation."""
    response = await client.post(
        "/api/v1/exports/csv",
        json={"export_type": "grading_results"},
        headers=authenticated_headers,
    )
    assert response.status_code == 201
    assert response.json()["export_status"] == "pending"
