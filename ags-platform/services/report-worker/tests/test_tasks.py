import sys
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

if "weasyprint" not in sys.modules:
    sys.modules["weasyprint"] = MagicMock()
if "pdf2image" not in sys.modules:
    sys.modules["pdf2image"] = MagicMock()

import redis

redis.from_url = MagicMock()

from app.tasks import generate_export, generate_report, generate_slab_label
from db_core.models.scan import ExportJob, GradingResult, Report, Scan


@pytest.fixture(autouse=True)
def mock_celery_task():
    with patch("app.tasks.celery") as m:
        m.request.retries = 0
        yield m


@pytest.fixture
def mock_session():
    session = MagicMock()
    return session


@patch("app.tasks.sync_tenant_session")
@patch("app.tasks._storage")
@patch("app.tasks._pdf_engine")
@patch("app.tasks._webhook")
def test_generate_report_versioning_and_immutability(
    mock_webhook, mock_pdf, mock_storage, mock_session_ctx, mock_session
):
    """Test that report generation increments version and creates new rows (immutability)."""
    scan_id = str(uuid.uuid4())
    org_id = str(uuid.uuid4())

    mock_session_ctx.return_value.__enter__.return_value = mock_session

    # 1. Setup mocks for Scan and Grade
    scan = Scan(id=uuid.UUID(scan_id), card_id=uuid.uuid4())
    grade = GradingResult(id=uuid.uuid4(), final_grade=9.0)
    mock_session.get.side_effect = lambda model, oid: scan if model == Scan else None

    # 2. Mock latest version query (returns 1)
    mock_max_ver = MagicMock()
    mock_max_ver.scalar.return_value = 1

    # 3. Mock grade query
    mock_grade_res = MagicMock()
    mock_grade_res.scalar_one_or_none.return_value = grade

    mock_session.execute.side_effect = [mock_max_ver, mock_grade_res, MagicMock()]

    # 4. Mock Storage & PDF
    mock_storage.upload_file = AsyncMock(
        return_value=f"s3://reports/{org_id}/{scan_id}/v2/certificate.pdf"
    )
    mock_storage.parse_s3_uri.return_value = ("bucket", "key")
    mock_pdf.render_to_pdf.return_value = b"fake-pdf"
    mock_pdf.generate_verification_code.return_value = "VCODE"
    mock_webhook.trigger.return_value = AsyncMock()()

    # Run task
    result = generate_report.__wrapped__(scan_id, org_id, force=True)

    assert result["status"] == "completed"

    # Verify a NEW Report row was added with version 2
    added_objs = [call.args[0] for call in mock_session.add.call_args_list]
    report_obj = next(obj for obj in added_objs if isinstance(obj, Report))
    assert report_obj.report_version == 2
    assert "v2" in report_obj.pdf_s3_uri
    assert report_obj.report_status == "completed"


@patch("app.tasks.sync_tenant_session")
@patch("app.tasks._webhook")
def test_generate_report_failure_path(mock_webhook, mock_session_ctx, mock_session):
    """Test that failures are persisted to the database and events are published."""
    scan_id = str(uuid.uuid4())
    org_id = str(uuid.uuid4())

    mock_session_ctx.return_value.__enter__.return_value = mock_session

    # Force an error
    mock_session.get.side_effect = Exception("DB Timeout")
    mock_webhook.trigger.return_value = AsyncMock()()

    generate_report.request.retries = 99
    generate_report.max_retries = 3

    # Run task
    result = generate_report.__wrapped__(scan_id, org_id)
    assert result["status"] == "failed"

    # Verify failure record was created in a NEW session
    # Note: the actual code uses a second sync_tenant_session in the except block
    assert mock_session_ctx.call_count >= 2

    # Check that a failed report was added
    fail_objs = []
    for call in mock_session.add.call_args_list:
        fail_objs.append(call.args[0])

    failed_report = next(obj for obj in fail_objs if isinstance(obj, Report))
    assert failed_report.report_status == "failed"
    assert "DB Timeout" in failed_report.metadata_json["error"]


@patch("app.tasks.sync_tenant_session")
@patch("app.tasks._storage")
@patch("app.tasks._webhook")
def test_generate_export_chunking(mock_webhook, mock_storage, mock_session_ctx, mock_session):
    """Test that export uses chunked partitions for memory efficiency."""
    export_id = str(uuid.uuid4())
    org_id = str(uuid.uuid4())

    mock_session_ctx.return_value.__enter__.return_value = mock_session

    job = ExportJob(id=uuid.UUID(export_id), export_type="grading_results", export_status="pending")
    mock_session.get.return_value = job

    # Mock streaming result
    mock_result = MagicMock()
    # partitions() returns an iterable of partitions
    mock_result.partitions.return_value = [
        [(GradingResult(final_grade=9.0), Scan(id=uuid.uuid4()), None)]
    ]
    mock_session.execute.return_value = mock_result
    mock_storage.upload_file.return_value = AsyncMock()()
    mock_webhook.trigger.return_value = AsyncMock()()

    generate_export.__wrapped__(export_id, org_id)

    # Verify execution options for yield_per were set
    assert mock_session.execute.called
    args, _ = mock_session.execute.call_args
    stmt = args[0]
    assert stmt._execution_options.get("yield_per") == 100


@patch("app.tasks.sync_tenant_session")
@patch("app.tasks._webhook")
def test_generate_slab_label_failure_path(mock_webhook, mock_session_ctx, mock_session):
    """Test that slab label failures are audited and reported."""
    scan_id = str(uuid.uuid4())
    org_id = str(uuid.uuid4())

    mock_session_ctx.return_value.__enter__.return_value = mock_session

    # Force error during first execute, but succeed in second (error handler)
    mock_session.execute.side_effect = [Exception("Slab Render Error"), MagicMock()]
    mock_webhook.trigger.return_value = AsyncMock()()
    mock_session.get.return_value = Scan(id=uuid.UUID(scan_id))

    generate_slab_label.request.retries = 99
    generate_slab_label.max_retries = 3

    generate_slab_label.__wrapped__(scan_id, org_id)

    # Verify AuditLog was created
    added_objs = [call.args[0] for call in mock_session.add.call_args_list]
    from db_core.models import AuditLog

    audit = next(obj for obj in added_objs if isinstance(obj, AuditLog))
    assert audit.action == "slab_label_failed"
    assert "Slab Render Error" in audit.after_json["error"]

    # Verify Webhook triggered
    assert mock_webhook.trigger.called
