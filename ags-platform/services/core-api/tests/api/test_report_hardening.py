import uuid
from unittest.mock import MagicMock

import pytest
from db_core.models.scan import GradingResult, Report, Scan
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_trigger_report_generation_not_found(client: AsyncClient, mock_db):
    """Test that generating a report for a non-existent scan returns 404 with AGSException format."""
    mock_db.get.return_value = None
    resp = await client.post(
        "/api/v1/reports/generate",
        json={"scan_id": str(uuid.uuid4()), "report_type": "grading_certificate"},
    )
    assert resp.status_code == 404
    data = resp.json()
    assert "error" in data
    assert data["error"] == "not_found"


@pytest.mark.asyncio
async def test_get_verification_payload_consistency(client: AsyncClient, mock_db, org_id):
    """Test that the internal verification payload matches the public one and includes the real grade."""
    report_id = uuid.uuid4()
    scan_id = uuid.uuid4()
    grade_id = uuid.uuid4()

    report = Report(
        id=report_id,
        scan_id=scan_id,
        org_id=org_id,
        grading_result_id=grade_id,
        verification_code="TEST-CODE-123",
        report_status="completed",
        report_hash="sha256-hash",
        generated_at=None,
    )
    grade = GradingResult(id=grade_id, final_grade=8.5, scan_id=scan_id, org_id=org_id)

    # Mock sequences
    mock_report_res = MagicMock()
    mock_report_res.scalar_one_or_none.return_value = report

    mock_grade_res = MagicMock()
    mock_grade_res.scalar_one_or_none.return_value = grade

    # 1st call: repo.get_by_id(report_id) -> Report
    # 2nd call: select(GradingResult) -> Grade
    mock_db.execute.side_effect = [mock_report_res, mock_grade_res]

    resp = await client.get(f"/api/v1/reports/{report_id}/verification-payload")
    assert resp.status_code == 200
    data = resp.json()
    assert data["final_grade"] == 8.5
    assert data["verification_code"] == "TEST-CODE-123"
    assert data["verification_status"] == "verified"


@pytest.mark.asyncio
async def test_public_verification_flow(client: AsyncClient, mock_db):
    """Test the public verification endpoint returns correctly mapped public fields."""
    # Mock the join query result
    from db_core.models.scan import Card

    mock_report = Report(id=uuid.uuid4(), verification_code="VCODE", report_status="completed")
    mock_scan = Scan(id=uuid.uuid4())
    mock_card = Card(player_name="LeBron James", year=2003)
    mock_grade = GradingResult(final_grade=10.0)

    # Mock row result
    mock_row = (mock_report, mock_scan, mock_card)
    mock_result = MagicMock()
    mock_result.first.return_value = mock_row

    # Mock grade result
    mock_grade_res = MagicMock()
    mock_grade_res.scalar_one_or_none.return_value = mock_grade

    # Sequence of executes: 1 for report join, 1 for grade
    mock_db.execute.side_effect = [mock_result, mock_grade_res]

    resp = await client.get("/api/v1/verification/reports/VCODE")
    assert resp.status_code == 200
    data = resp.json()
    assert data["card_name"] == "LeBron James"
    assert data["final_grade"] == 10.0
    assert data["verification_status"] == "verified"


@pytest.mark.asyncio
async def test_export_job_not_found(client: AsyncClient, mock_db):
    """Test that requesting a non-existent export job returns 404 AGSException."""
    mock_db.get.return_value = None
    resp = await client.get(f"/api/v1/exports/{uuid.uuid4()}")
    assert resp.status_code == 404
    assert resp.json()["error"] == "not_found"
