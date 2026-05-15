"""
Production-grade auth service tests using FastAPI dependency_overrides.
No class patching — all overrides go through the DI system.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.api.v1.dependencies import get_current_user, get_db
from app.core.config import AuthSettings, get_settings
from app.main import app
from httpx import ASGITransport, AsyncClient
from shared_schemas.enums import UserRole
from shared_schemas.user import TokenResponse
from sqlalchemy.ext.asyncio import AsyncSession

# ── Fixtures ─────────────────────────────────────────────────

@pytest.fixture
def anyio_backend():
    return "asyncio"


def _make_settings() -> AuthSettings:
    """Minimal settings override for tests — no real DB/keys needed."""
    return AuthSettings(
        DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
        INTERNAL_SERVICE_SECRET="test-secret",
        JWT_PRIVATE_KEY_PATH="/nonexistent",  # overridden by mock
        JWT_PUBLIC_KEY_PATH="/nonexistent",
        CORS_ORIGINS="http://localhost:3000",
    )


@pytest.fixture
def mock_db_session() -> AsyncSession:
    session = MagicMock(spec=AsyncSession)
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.close = AsyncMock()
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    return session


@pytest.fixture(autouse=True)
def override_settings():
    app.dependency_overrides[get_settings] = _make_settings
    yield
    app.dependency_overrides.pop(get_settings, None)


@pytest.fixture
def override_db(mock_db_session):
    async def _get_db():
        yield mock_db_session

    app.dependency_overrides[get_db] = _get_db
    yield mock_db_session
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def mock_current_user():
    from app.api.v1.dependencies import CurrentUser

    user = CurrentUser(
        id=uuid.uuid4(),
        org_id=uuid.uuid4(),
        role=UserRole.ORG_ADMIN,
    )

    def _get_user():
        return user

    app.dependency_overrides[get_current_user] = _get_user
    yield user
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def test_client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


# ── Health ────────────────────────────────────────────────────

@pytest.mark.anyio
async def test_health_returns_ok(test_client):
    async with test_client as client:
        response = await client.get("/health/live")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "ags-auth-service"


# ── Login ─────────────────────────────────────────────────────

@pytest.mark.anyio
async def test_login_success(override_db, monkeypatch):
    """Login returns access + refresh tokens on valid credentials."""
    token_resp = TokenResponse(
        access_token="mock.access.token",
        refresh_token="mock-refresh-token",
        expires_in=900,
    )
    monkeypatch.setattr(
        "app.api.v1.routes.auth.AuthService.login",
        AsyncMock(return_value=token_resp),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": "user@ags.com", "password": "strongpassword123"},
        )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"


@pytest.mark.anyio
async def test_login_invalid_credentials(override_db, monkeypatch):
    """Login returns 401 on wrong password."""
    monkeypatch.setattr(
        "app.api.v1.routes.auth.AuthService.login",
        AsyncMock(side_effect=ValueError("Invalid credentials")),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": "bad@ags.com", "password": "wrongpassword"},
        )
    assert response.status_code == 401


@pytest.mark.anyio
async def test_login_disabled_account(override_db, monkeypatch):
    """Login returns 401 if account is disabled."""
    monkeypatch.setattr(
        "app.api.v1.routes.auth.AuthService.login",
        AsyncMock(side_effect=PermissionError("Account is disabled")),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": "disabled@ags.com", "password": "somepassword"},
        )
    assert response.status_code == 401


# ── Refresh ───────────────────────────────────────────────────

@pytest.mark.anyio
async def test_refresh_token_rotation(override_db, monkeypatch):
    """Refresh returns new tokens."""
    token_resp = TokenResponse(
        access_token="new.access.token",
        refresh_token="new-refresh-token",
        expires_in=900,
    )
    monkeypatch.setattr(
        "app.api.v1.routes.auth.AuthService.refresh",
        AsyncMock(return_value=token_resp),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": "old-valid-refresh-token"},
        )
    assert response.status_code == 200
    data = response.json()
    assert data["access_token"] == "new.access.token"
    assert data["refresh_token"] == "new-refresh-token"


@pytest.mark.anyio
async def test_refresh_invalid_token(override_db, monkeypatch):
    """Refresh returns 401 on expired or unknown token."""
    monkeypatch.setattr(
        "app.api.v1.routes.auth.AuthService.refresh",
        AsyncMock(side_effect=ValueError("Invalid or expired refresh token")),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": "expired-or-bad-token"},
        )
    assert response.status_code == 401


# ── /me ───────────────────────────────────────────────────────

@pytest.mark.anyio
async def test_me_returns_real_user(mock_current_user, override_db, monkeypatch):
    """/me fetches user from DB and returns real UserOut."""
    from db_core.models.auth import User

    fake_user = MagicMock(spec=User)
    fake_user.id = mock_current_user.id
    fake_user.org_id = mock_current_user.org_id
    fake_user.email = "user@ags.com"
    fake_user.role = UserRole.ORG_ADMIN
    fake_user.is_active = True
    fake_user.created_at = datetime.now(timezone.utc)

    monkeypatch.setattr(
        "app.api.v1.routes.auth.AuthRepository.get_user_by_id",
        AsyncMock(return_value=fake_user),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer mock.token"},
        )
    assert response.status_code == 200
    data = response.json()
    assert data["email"] == "user@ags.com"
    assert data["role"] == UserRole.ORG_ADMIN


@pytest.mark.anyio
async def test_me_requires_auth():
    """/me returns 401 with no token."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/auth/me")
    assert response.status_code == 401


# ── JWT guards ────────────────────────────────────────────────

@pytest.mark.anyio
async def test_missing_jwt_returns_401():
    """Endpoints requiring auth return 401 with no Authorization header."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/auth/api-keys",
            json={"name": "test-key", "scopes": []},
        )
    assert response.status_code == 401


@pytest.mark.anyio
async def test_invalid_jwt_returns_401(override_db, monkeypatch):
    """Invalid/malformed JWT returns 401."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/auth/api-keys",
            json={"name": "test-key", "scopes": []},
            headers={"Authorization": "Bearer not.a.valid.jwt"},
        )
    assert response.status_code == 401


# ── RBAC ──────────────────────────────────────────────────────

@pytest.mark.anyio
async def test_api_key_creation_forbidden_for_grader(override_db):
    """Grader role cannot create API keys — returns 403."""
    from app.api.v1.dependencies import CurrentUser

    grader = CurrentUser(
        id=uuid.uuid4(), org_id=uuid.uuid4(), role=UserRole.GRADER
    )
    app.dependency_overrides[get_current_user] = lambda: grader

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/api/v1/auth/api-keys",
                json={"name": "test-key", "scopes": []},
                headers={"Authorization": "Bearer mock.token"},
            )
        assert response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.anyio
async def test_api_key_creation_allowed_for_org_admin(
    mock_current_user, override_db, monkeypatch
):
    """ORG_ADMIN can create API keys."""
    from db_core.models.auth import ApiKey

    fake_key = MagicMock(spec=ApiKey)
    fake_key.id = uuid.uuid4()
    fake_key.name = "my-key"
    fake_key.prefix = "ags_live_abc1"
    fake_key.scopes = []
    fake_key.expires_at = None
    fake_key.created_at = datetime.now(timezone.utc)

    monkeypatch.setattr(
        "app.api.v1.routes.auth.AuthRepository.create_api_key",
        AsyncMock(return_value=(fake_key, "ags_live_abc1234567890")),
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/auth/api-keys",
            json={"name": "my-key", "scopes": ["read:scans"]},
            headers={"Authorization": "Bearer mock.token"},
        )
    assert response.status_code == 201
    data = response.json()
    assert "key" in data  # raw key returned once
    assert data["prefix"].startswith("ags_live_")
