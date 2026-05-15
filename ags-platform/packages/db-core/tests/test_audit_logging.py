import uuid
from unittest.mock import MagicMock

import pytest
from db_core.models import Scan
from db_core.repositories.scan import ScanRepository


@pytest.mark.asyncio
async def test_audit_log_created_on_review_submission(db_session):
    """
    Verify that ScanRepository.create_review triggers an audit log.
    Note: Using mock session as per conftest.py pattern.
    """
    org_id = uuid.uuid4()
    scan_id = uuid.uuid4()
    user_id = uuid.uuid4()

    # Setup mock returns
    mock_scan = Scan(id=scan_id, org_id=org_id, status="ai_completed")

    # First execute: select GradingResult
    res1 = MagicMock()
    res1.scalar_one_or_none.return_value = None  # No previous grade

    # Second execute: update status
    res2 = MagicMock()
    res2.rowcount = 1

    db_session.execute.side_effect = [res1, res2]

    repo = ScanRepository(db_session, org_id)

    # Execute
    await repo.create_review(
        scan_id=scan_id, reviewer_id=user_id, override_grade=9.5, notes="Manual check"
    )

    # Verify audit_log was called
    print(f"Session calls: {db_session.add.call_args_list}")
    audit_logs = [call.args[0] for call in db_session.add.call_args_list]
    print(f"Entities added: {audit_logs}")

    audit_logs = [obj for obj in audit_logs if obj.__class__.__name__ == "AuditLog"]

    assert len(audit_logs) > 0
    log = audit_logs[0]
    assert log.action == "expert_review_submitted"
    assert log.entity_type == "scan"
    assert log.entity_id == scan_id
    assert log.org_id == org_id
    assert log.actor_id == user_id
    assert "review_session_id" in log.metadata_json
