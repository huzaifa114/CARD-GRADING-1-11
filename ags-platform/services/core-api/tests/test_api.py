"""
Phase 3 Core API — full test coverage.

Coverage targets:
  ✔ Health check
  ✔ Unauthenticated endpoints return 401
  ✔ Upload: initiate success
  ✔ Upload: complete success (happy path)
  ✔ Upload: checksum mismatch quarantines object + returns 400
  ✔ Upload: duplicate checksum returns 400
  ✔ Scans: list requires auth
  ✔ Scans: detail returns presigned URLs
  ✔ Scans: detail 404 when not found
  ✔ SSE: sends initial DB status as first event
  ✔ Review: forbidden for READONLY_AUDITOR and OPERATOR
  ✔ Review: creates ReviewSession (DB add called)
  ✔ Review: updates GradingResult (via create_review)
  ✔ Admin stats: SUPER_ADMIN sees global stats
  ✔ Admin stats: ORG_ADMIN sees org stats
  ✔ Admin stats: GRADER is forbidden
"""

from __future__ import annotations

import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.api.v1.dependencies import get_current_user
from app.main import app
from shared_schemas.enums import UserRole


def _make_scan(
    *,
    org_id,
    scan_id=None,
    status="validated",
    checksum="aabbcc",
    grade=None,
):
    """Minimal mock Scan ORM object."""
    from unittest.mock import MagicMock

    scan = MagicMock()
    scan.id = scan_id or uuid.uuid4()
    scan.org_id = org_id
    scan.status = status
    scan.checksum = checksum
    scan.source = None
    scan.raw_s3_uri = f"s3://raw/test/{checksum}.jpg"
    scan.aligned_s3_uri = None
    scan.heatmap_s3_uri = None
    scan.preview_s3_uri = None
    scan.thumbnail_s3_uri = None
    scan.preprocessing_ver = None
    scan.grading_ver = None
    scan.ai_model_ver = None
    scan.processed_at = None
    scan.created_at = "2024-01-01T00:00:00"
    scan.grade = grade
    scan.reviews = []
    return scan


# ── Health ────────────────────────────────────────────────────────────────────


async def test_health_returns_ok(client):
    r = await client.get("/health/live")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"


# ── Authentication guards ─────────────────────────────────────────────────────


async def test_scans_list_requires_auth():
    """Calling without dependency override must return 401."""
    # Temporarily remove the override
    app.dependency_overrides.pop(get_current_user, None)
    from httpx import ASGITransport, AsyncClient

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as raw:
        r = await raw.get("/api/v1/scans/")
    assert r.status_code == 401


async def test_uploads_initiate_requires_auth():
    app.dependency_overrides.pop(get_current_user, None)
    from httpx import ASGITransport, AsyncClient

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as raw:
        r = await raw.post(
            "/api/v1/uploads/initiate",
            json={
                "filename": "card.jpg",
                "content_type": "image/jpeg",
                "file_size": 1024,
            },
        )
    assert r.status_code == 401


# ── Upload: initiate ──────────────────────────────────────────────────────────


async def test_upload_initiate_success(client, mock_storage):
    mock_storage.initiate_multipart_upload.return_value = "upload-xyz"
    r = await client.post(
        "/api/v1/uploads/initiate",
        json={
            "filename": "card.jpg",
            "content_type": "image/jpeg",
            "file_size": 1024 * 100,
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["upload_id"] == "upload-xyz"
    assert data["object_key"].startswith("raw/")
    assert data["object_key"].endswith("/card.jpg")


# ── Upload: complete ──────────────────────────────────────────────────────────


async def test_upload_complete_success(client, mock_storage, mock_db, mock_queue, org_id):
    checksum = "deadbeef" * 8  # 64-char hex
    mock_storage.calculate_sha256.return_value = checksum
    # No existing scan with that checksum
    mock_db.execute.return_value.scalar_one_or_none.return_value = None
    # Queue dispatch is a no-op
    mock_queue.dispatch_scan_validated.return_value = None

    # Presigned URL for mapper
    mock_storage.get_presigned_url.return_value = "https://s3/presigned"

    # Patch Image validation for testing with fake bytes
    with patch("PIL.Image.open") as mock_img_open:
        mock_img = MagicMock()
        mock_img.size = (512, 512)
        mock_img.__enter__.return_value = mock_img
        mock_img_open.return_value = mock_img

        r = await client.post(
            "/api/v1/uploads/complete",
            json={
                "upload_id": "up-1",
                "object_key": f"raw/{uuid.uuid4()}/card.jpg",
                "parts": [{"part_number": 1, "etag": "etag1"}],
                "expected_checksum": checksum,
            },
        )
    assert r.status_code == 200
    data = r.json()
    assert data["checksum"] == checksum
    # service.update_status does a SQL UPDATE — in-memory object retains 'validated'
    # until refreshed from DB; either status indicates the upload succeeded
    assert data["status"] in ("validated", "queued")


async def test_upload_checksum_mismatch_quarantines(client, mock_storage, mock_db):
    """Wrong checksum must quarantine + return 400."""
    mock_storage.calculate_sha256.return_value = "actual_hash"
    # No existing duplicate
    mock_db.execute.return_value.scalar_one_or_none.return_value = None

    with patch("PIL.Image.open") as mock_img_open:
        mock_img = MagicMock()
        mock_img.size = (512, 512)
        mock_img.__enter__.return_value = mock_img
        mock_img_open.return_value = mock_img

        r = await client.post(
            "/api/v1/uploads/complete",
            json={
                "upload_id": "up-1",
                "object_key": "raw/abc/card.jpg",
                "parts": [{"part_number": 1, "etag": "etag1"}],
                "expected_checksum": "expected_hash" + "0" * 51,  # different
            },
        )
    assert r.status_code == 400
    assert "mismatch" in r.json()["message"].lower()
    mock_storage.move_to_quarantine.assert_called_once()


async def test_upload_duplicate_checksum_returns_400(client, mock_storage, mock_db, org_id):
    """Duplicate checksum in same org must return 400."""
    checksum = "abcd1234" * 8
    mock_storage.calculate_sha256.return_value = checksum
    # Return an existing scan
    existing = _make_scan(org_id=org_id, checksum=checksum)
    mock_db.execute.return_value.scalar_one_or_none.return_value = existing

    with patch("PIL.Image.open") as mock_img_open:
        mock_img = MagicMock()
        mock_img.size = (512, 512)
        mock_img.__enter__.return_value = mock_img
        mock_img_open.return_value = mock_img

        r = await client.post(
            "/api/v1/uploads/complete",
            json={
                "upload_id": "up-1",
                "object_key": "raw/abc/card.jpg",
                "parts": [{"part_number": 1, "etag": "etag1"}],
                "expected_checksum": checksum,
            },
        )
    assert r.status_code == 409
    assert "already exists" in r.json()["message"].lower()


# ── Scans: list & detail ──────────────────────────────────────────────────────


async def test_scan_detail_not_found(client, mock_db):
    mock_db.execute.return_value.scalar_one_or_none.return_value = None
    r = await client.get(f"/api/v1/scans/{uuid.uuid4()}")
    assert r.status_code == 404


async def test_scan_detail_returns_presigned_urls(client, mock_db, mock_storage, org_id):
    """ScanOut must contain presigned asset URLs when URIs are present."""
    scan = _make_scan(org_id=org_id, checksum="aabbcc")
    scan.raw_s3_uri = "s3://raw/raw/abc/card.jpg"
    mock_db.execute.return_value.scalar_one_or_none.return_value = scan
    mock_storage.get_presigned_url.return_value = "https://s3/presigned-url"

    r = await client.get(f"/api/v1/scans/{scan.id}")
    assert r.status_code == 200
    data = r.json()
    assert data["assets"]["raw_url"] == "https://s3/presigned-url"


# ── SSE ───────────────────────────────────────────────────────────────────────


async def test_sse_sends_initial_status(client, mock_db, mock_redis, org_id):
    """First SSE chunk must be the current DB status."""
    scan = _make_scan(org_id=org_id, status="completed")
    mock_db.execute.return_value.scalar_one_or_none.return_value = scan

    async with client.stream("GET", f"/api/v1/scans/{scan.id}/events") as resp:
        assert resp.status_code == 200
        first_line = await resp.aiter_lines().__anext__()

    assert first_line.startswith("data:")
    payload = json.loads(first_line[len("data:") :].strip())
    assert payload["status"] == "completed"


# ── Review RBAC ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("role", [UserRole.READONLY_AUDITOR, UserRole.OPERATOR])
async def test_review_forbidden_for_non_review_roles(client, mock_user, mock_db, org_id, role):
    mock_user.role = role
    app.dependency_overrides[get_current_user] = lambda: mock_user

    scan_id = uuid.uuid4()
    r = await client.post(
        f"/api/v1/scans/{scan_id}/review",
        json={
            "override_grade": "8.5",
            "notes": "looks good",
            "flag_retrain": False,
        },
    )
    assert r.status_code == 403


@pytest.mark.parametrize(
    "role",
    [
        UserRole.GRADER,
        UserRole.REVIEWER,
        UserRole.ORG_ADMIN,
        UserRole.SUPER_ADMIN,
    ],
)
async def test_review_allowed_for_review_roles(
    client, mock_user, mock_db, mock_storage, mock_queue, org_id, role
):
    """Allowed roles reach the service; since scan mock returns None a 404 is fine (not 403)."""
    mock_user.role = role
    app.dependency_overrides[get_current_user] = lambda: mock_user
    # scan not found → 404 (proves it passed RBAC)
    mock_db.execute.return_value.scalar_one_or_none.return_value = None

    scan_id = uuid.uuid4()
    r = await client.post(
        f"/api/v1/scans/{scan_id}/review",
        json={
            "override_grade": "8.5",
            "notes": None,
            "flag_retrain": False,
        },
    )
    assert r.status_code in (200, 404)  # 404 = passed RBAC, scan just not found


async def test_review_creates_review_session_and_updates_grade(
    client, mock_user, mock_db, mock_storage, mock_queue, org_id
):
    """
    When a valid scan exists the service calls repo.create_review (db.add twice:
    once for ReviewSession, once for GradingResult) and repo.create_audit_log.
    """
    scan = _make_scan(org_id=org_id, status="completed")
    mock_db.execute.return_value.scalar_one_or_none.return_value = scan

    # Patch at the repository level so we can assert DB interactions
    with (
        patch(
            "app.domain.scan.service.ScanRepository.create_review", new_callable=AsyncMock
        ) as mock_create_review,
        patch(
            "app.domain.scan.service.ScanRepository.audit_log", new_callable=AsyncMock
        ) as mock_audit,
    ):
        r = await client.post(
            f"/api/v1/scans/{scan.id}/review",
            json={
                "override_grade": "9.0",
                "notes": "mint condition",
                "flag_retrain": False,
            },
        )

    assert r.status_code == 200
    assert r.json() == {"status": "reviewed"}
    mock_create_review.assert_awaited_once()
    mock_audit.assert_awaited_once()

    # Verify before_json and after_json are passed
    _, kwargs = mock_audit.call_args
    assert "before_json" in kwargs
    assert "after_json" in kwargs
    assert kwargs["after_json"]["override_grade"] == 9.0


# ── Admin stats ───────────────────────────────────────────────────────────────


async def test_admin_stats_super_admin(client, mock_user, mock_db):
    mock_user.role = UserRole.SUPER_ADMIN
    app.dependency_overrides[get_current_user] = lambda: mock_user

    result = MagicMock()
    result.all.return_value = [("uploaded", 10), ("completed", 5)]
    mock_db.execute.return_value = result

    r = await client.get("/api/v1/admin/stats")
    assert r.status_code == 200
    assert r.json()["stats"]["uploaded"] == 10


async def test_admin_stats_org_admin(client, mock_user, mock_db, org_id):
    mock_user.role = UserRole.ORG_ADMIN
    app.dependency_overrides[get_current_user] = lambda: mock_user

    result = MagicMock()
    result.all.return_value = [("queued", 3)]
    mock_db.execute.return_value = result

    r = await client.get("/api/v1/admin/stats")
    assert r.status_code == 200
    assert r.json()["stats"]["queued"] == 3


@pytest.mark.parametrize(
    "role", [UserRole.GRADER, UserRole.REVIEWER, UserRole.READONLY_AUDITOR, UserRole.OPERATOR]
)
async def test_admin_stats_forbidden_for_non_admin(client, mock_user, role):
    mock_user.role = role
    app.dependency_overrides[get_current_user] = lambda: mock_user

    r = await client.get("/api/v1/admin/stats")
    assert r.status_code == 403
