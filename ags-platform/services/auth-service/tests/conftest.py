from __future__ import annotations

import pytest
from app.main import limiter


@pytest.fixture(autouse=True)
def reset_limiter():
    """Reset rate limiter storage before every test to ensure isolation."""
    if hasattr(limiter, "_storage") and limiter._storage:
        limiter._storage.reset()
    yield

@pytest.fixture(autouse=True)
def mock_jwt_keys(monkeypatch):
    """Mock JWT key loading to avoid disk access for nonexistent paths in tests."""
    mock_key = "-----BEGIN PUBLIC KEY-----\nMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE\n-----END PUBLIC KEY-----"
    monkeypatch.setattr("app.core.security._load_public_key", lambda path: mock_key)
    monkeypatch.setattr("app.core.security._load_private_key", lambda path: mock_key)
    yield
