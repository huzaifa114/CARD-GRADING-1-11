"""
Rate limiting and security header tests.
Fix #2: makes real sequential requests to trigger the 429 response.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from app.api.v1.dependencies import get_db
from app.core.config import AuthSettings, get_settings
from app.main import app
from httpx import ASGITransport, AsyncClient


def _make_settings() -> AuthSettings:
    return AuthSettings(
        DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
        INTERNAL_SERVICE_SECRET="test-secret",
        JWT_PRIVATE_KEY_PATH="/nonexistent",
        JWT_PUBLIC_KEY_PATH="/nonexistent",
        CORS_ORIGINS="http://localhost:3000",
    )


@pytest.fixture(autouse=True)
def override_settings():
    app.dependency_overrides[get_settings] = _make_settings
    yield
    app.dependency_overrides.pop(get_settings, None)


@pytest.fixture
def override_db():
    session = MagicMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.close = AsyncMock()

    async def _get_db():
        yield session

    app.dependency_overrides[get_db] = _get_db
    yield session
    app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_login_rate_limit_returns_429(override_db, monkeypatch):
    """
    Fix #2: Make 11 sequential login requests from the same IP.
    The first 10 must return 401 (wrong credentials).
    The 11th must return 429 (rate limit exceeded).
    Uses slowapi's default in-memory store — limit is 10/minute.
    """
    call_count = 0

    async def _reject_login(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        raise ValueError("Invalid credentials")

    monkeypatch.setattr(
        "app.api.v1.routes.auth.AuthService.login",
        _reject_login,
    )

    # Reset limiter storage between test runs
    from app.main import limiter
    limiter._storage.reset()  # type: ignore[union-attr]

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"X-Forwarded-For": "10.0.9.9"},
    ) as client:
        responses = []
        for i in range(11):
            resp = await client.post(
                "/api/v1/auth/login",
                json={"email": f"user{i}@ags.com", "password": "wrongpass"},
            )
            responses.append(resp.status_code)

    # First 10: rejected by service (401)
    for i, code in enumerate(responses[:10]):
        assert code == 401, f"Request {i+1} expected 401, got {code}"

    # 11th: rate limited (429)
    assert responses[10] == 429, (
        f"11th request must be 429 (rate limited), got {responses[10]}"
    )


@pytest.mark.asyncio
async def test_security_headers_present():
    """Health endpoint must include all required security headers."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("x-frame-options") == "DENY"
    assert response.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "x-request-id" in response.headers


@pytest.mark.asyncio
async def test_request_id_propagated():
    """X-Request-ID sent by client must be echoed in response."""
    custom_id = "test-request-id-abc123"
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(
            "/health/live",
            headers={"X-Request-ID": custom_id},
        )

    assert response.headers.get("x-request-id") == custom_id
