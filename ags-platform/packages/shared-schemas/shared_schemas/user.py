# from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import EmailStr, Field

from shared_schemas.common import AGSBaseModel
from shared_schemas.enums import UserRole


class UserOut(AGSBaseModel):
    id: UUID
    org_id: UUID
    email: EmailStr
    role: UserRole
    is_active: bool
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    created_at: datetime


class LoginRequest(AGSBaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserRegisterRequest(AGSBaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    org_name: str = Field(min_length=1, max_length=100)


class TokenResponse(AGSBaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105 — OAuth2 standard value, not a secret
    expires_in: int  # seconds


class RefreshRequest(AGSBaseModel):
    refresh_token: str


class ApiKeyCreateRequest(AGSBaseModel):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str] = Field(default_factory=list)
    expires_days: Optional[int] = Field(default=None, ge=1, le=365)


class ApiKeyResponse(AGSBaseModel):
    id: UUID
    name: str
    prefix: str
    key: Optional[str] = None  # Only returned on creation, never again
    scopes: list[str]
    expires_at: Optional[datetime] = None
    created_at: datetime
