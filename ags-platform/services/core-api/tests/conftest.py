from __future__ import annotations

import os
import uuid
from unittest.mock import AsyncMock, MagicMock

# ── Environment variables must be set BEFORE any app import ──────────────────
os.environ["DATABASE_URL"] = "postgresql+asyncpg://user:pass@localhost/testdb"
os.environ["REDIS_URL"] = "redis://localhost:6379/0"
os.environ["S3_ENDPOINT_URL"] = "http://localhost:9000"
os.environ["S3_ACCESS_KEY"] = "test"
os.environ["S3_SECRET_KEY"] = "test"
os.environ["APP_ENV"] = "testing"

import pytest
from app.api.v1.dependencies import (
    CurrentUser,
    get_current_user,
    get_db,
    get_queue,
    get_redis,
    get_scoped_db,
    get_storage,
)
from app.main import app
from shared_schemas.enums import UserRole

# ── Shared fixtures ───────────────────────────────────────────────────────────


@pytest.fixture
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def user_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def mock_user(org_id, user_id):
    return CurrentUser(user_id, org_id, UserRole.ORG_ADMIN)


@pytest.fixture
def mock_storage():
    s = AsyncMock()
    # Sensible defaults
    s.initiate_multipart_upload.return_value = "upload-abc"
    s.complete_multipart_upload.return_value = None
    s.calculate_sha256.return_value = "aabbcc"
    s.get_presigned_url.return_value = "https://example.com/presigned"
    s.get_upload_part_url.return_value = "https://example.com/upload-part"
    s.download_file.return_value = b"fake-image-bytes"
    s.move_to_quarantine.return_value = None
    return s


@pytest.fixture
def mock_db():
    """
    Minimal AsyncSession double.
    Tests that need specific query results should override
    mock_db.execute.return_value.scalar_one_or_none / .all explicitly.
    """
    from datetime import datetime, timezone

    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    result.all.return_value = []
    result.rowcount = 1  # default success for UPDATE statements
    session.execute.return_value = result
    session.add = MagicMock()
    session.flush = AsyncMock()

    async def _refresh(obj):
        """Simulate DB hydrating server-side defaults after flush."""
        if not getattr(obj, "created_at", None):
            obj.created_at = datetime.now(timezone.utc)

    session.refresh = _refresh
    return session


@pytest.fixture
def mock_redis():
    client = AsyncMock()
    pubsub = AsyncMock()
    # Default: no messages, triggers keepalive
    pubsub.get_message.return_value = None
    client.pubsub.return_value = pubsub
    return client


@pytest.fixture
def mock_queue():
    return AsyncMock()


@pytest.fixture
async def client(mock_user, mock_db, mock_storage, mock_redis, mock_queue):
    """
    Fully wired test client.
    Lifespan infrastructure is patched so no real DB/Redis/S3 connections are made.
    All request-scoped dependencies are replaced with test doubles.
    """
    from unittest.mock import MagicMock, patch

    mock_engine = MagicMock()
    mock_engine.dispose = AsyncMock()
    mock_session_factory = MagicMock(return_value=MagicMock())

    with (
        patch("app.main.create_engine", return_value=mock_engine),
        patch("app.main.create_session_factory", return_value=mock_session_factory),
        patch("app.main.StorageClient", return_value=mock_storage),
        patch("app.main.aioredis.from_url", return_value=mock_redis),
    ):
        from app.api.v1.dependencies import get_authenticated_identity

        app.dependency_overrides[get_current_user] = lambda: mock_user
        app.dependency_overrides[get_authenticated_identity] = lambda: mock_user
        app.dependency_overrides[get_db] = lambda: mock_db
        app.dependency_overrides[get_scoped_db] = lambda: mock_db
        app.dependency_overrides[get_storage] = lambda: mock_storage
        app.dependency_overrides[get_redis] = lambda: mock_redis
        app.dependency_overrides[get_queue] = lambda: mock_queue

        from httpx import ASGITransport, AsyncClient

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac

    app.dependency_overrides.clear()


@pytest.fixture
async def unauthenticated_client():
    from httpx import ASGITransport, AsyncClient

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def authenticated_headers():
    return {"Authorization": "Bearer test-token"}


def _make_scan(
    *,
    org_id: uuid.UUID,
    scan_id: uuid.UUID | None = None,
    status: str = "validated",
    checksum: str = "aabbcc",
    grade=None,
):
    """Build a minimal mock Scan ORM object for tests."""
    scan = MagicMock()
    scan.id = scan_id or uuid.uuid4()
    scan.org_id = org_id
    scan.status = status
    scan.checksum = checksum
    scan.source = None
    scan.raw_s3_uri = f"s3://raw/test/{checksum}.jpg"
    scan.aligned_s3_uri = None
    scan.heatmap_s3_uri = None
    scan.preprocessing_ver = None
    scan.grading_ver = None
    scan.ai_model_ver = None
    scan.processed_at = None
    scan.created_at = "2024-01-01T00:00:00"
    scan.grade = grade
    scan.reviews = []
    return scan
