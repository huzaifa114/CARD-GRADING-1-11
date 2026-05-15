from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from typing import Optional

from app.core.config import AuthSettings, get_settings
from app.core.security import decode_access_token, verify_service_token
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from shared_schemas.enums import UserRole
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

bearer_scheme = HTTPBearer(auto_error=False)


# ── DB session dependency ─────────────────────────────────────

async def get_db(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that reads session_factory from app.state
    (set during lifespan startup) and yields a managed AsyncSession.
    """
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


# ── Current user ──────────────────────────────────────────────

class CurrentUser:
    """Resolved authenticated user injected by FastAPI dependency."""

    __slots__ = ("id", "org_id", "role")

    def __init__(self, id: uuid.UUID, org_id: uuid.UUID, role: UserRole) -> None:
        self.id = id
        self.org_id = org_id
        self.role = role


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    settings: AuthSettings = Depends(get_settings),
) -> CurrentUser:
    """Extract and validate JWT from Authorization header."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(settings, credentials.credentials)
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    return CurrentUser(
        id=uuid.UUID(payload["sub"]),
        org_id=uuid.UUID(payload["org_id"]),
        role=UserRole(payload["role"]),
    )


# ── RBAC guard ────────────────────────────────────────────────

def require_roles(*roles: UserRole):
    """Dependency factory that enforces RBAC role check."""

    async def guard(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not permitted to perform this action",
            )
        return user

    return guard


# ── Internal service token guard ──────────────────────────────

async def verify_internal_service_token(
    request: Request,
    settings: AuthSettings = Depends(get_settings),
) -> None:
    """
    Guard for internal service-to-service endpoints.
    Uses HMAC-SHA256 with timestamp to prevent replay attacks.
    """
    token = request.headers.get("X-Service-Token")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing service token",
        )
    if not verify_service_token(settings.INTERNAL_SERVICE_SECRET, token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or expired service token",
        )
