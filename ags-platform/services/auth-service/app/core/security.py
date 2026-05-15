from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from app.core.config import AuthSettings
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from jose import jwt

_ph = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)


# ── Password hashing ─────────────────────────────────────────

def hash_password(password: str) -> str:
    """Hash a password using Argon2id."""
    return _ph.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _ph.verify(hashed, plain)
    except VerifyMismatchError:
        return False


# ── Token hashing ────────────────────────────────────────────

def hash_token(token: str) -> str:
    """SHA-256 hash for storing refresh tokens and API keys."""
    return hashlib.sha256(token.encode()).hexdigest()


# ── JWT key loading (cached — reads from disk once per process) ───────────

@lru_cache(maxsize=1)
def _load_private_key(path: str) -> str:
    key = Path(path).read_text()
    if not key.strip():
        raise ValueError(f"Private key file is empty: {path}")
    return key


@lru_cache(maxsize=1)
def _load_public_key(path: str) -> str:
    key = Path(path).read_text()
    if not key.strip():
        raise ValueError(f"Public key file is empty: {path}")
    return key


# ── JWT creation & validation ─────────────────────────────────

def create_access_token(
    settings: AuthSettings,
    subject: str,
    org_id: str,
    role: str,
    dealer_id: str | None = None,
    client_id: str | None = None,
    extra_claims: dict | None = None,
) -> str:
    """Create a short-lived RS256 JWT access token."""
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
    payload: dict = {
        "sub": subject,
        "org_id": org_id,
        "role": role,
        "dealer_id": dealer_id,
        "client_id": client_id,
        "iat": now,
        "exp": expire,
        "jti": str(uuid.uuid4()),
        **(extra_claims or {}),
    }
    private_key = _load_private_key(settings.JWT_PRIVATE_KEY_PATH)
    return jwt.encode(payload, private_key, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(settings: AuthSettings, token: str) -> dict:
    """Decode and validate a JWT access token. Raises JWTError on failure."""
    public_key = _load_public_key(settings.JWT_PUBLIC_KEY_PATH)
    return jwt.decode(
        token,
        public_key,
        algorithms=[settings.JWT_ALGORITHM],
    )


# ── Refresh token ─────────────────────────────────────────────

def generate_refresh_token() -> str:
    """Generate a cryptographically secure opaque refresh token."""
    return secrets.token_urlsafe(64)


# ── API key ───────────────────────────────────────────────────

def generate_api_key() -> tuple[str, str, str]:
    """
    Returns (raw_key, prefix, key_hash).
    raw_key is shown ONLY once at creation time.
    """
    raw = "ags_live_" + secrets.token_urlsafe(40)
    prefix = raw[:16]
    key_hash = hash_token(raw)
    return raw, prefix, key_hash


# ── Internal service-to-service auth (HMAC-based) ─────────────

def generate_service_token(secret: str, service_name: str, timestamp: int) -> str:
    """
    Generate a short-lived HMAC-SHA256 service token.
    Format: <service_name>:<timestamp>:<signature>
    Callers must provide current UTC Unix timestamp.
    """
    message = f"{service_name}:{timestamp}".encode()
    signature = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return f"{service_name}:{timestamp}:{signature}"


def verify_service_token(secret: str, token: str, max_age_seconds: int = 300) -> bool:
    """
    Verify an HMAC service token. Returns False if expired or invalid.
    Tokens are valid for max_age_seconds (default 5 minutes).
    """
    try:
        parts = token.split(":")
        if len(parts) != 3:
            return False
        service_name, timestamp_str, provided_sig = parts
        timestamp = int(timestamp_str)
        now = int(datetime.now(timezone.utc).timestamp())
        if abs(now - timestamp) > max_age_seconds:
            return False  # Token expired
        message = f"{service_name}:{timestamp}".encode()
        expected_sig = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected_sig, provided_sig)
    except (ValueError, AttributeError):
        return False
