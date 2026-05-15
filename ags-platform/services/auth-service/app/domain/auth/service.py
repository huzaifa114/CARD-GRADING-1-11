from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from app.core.config import AuthSettings
from app.core.security import (
    create_access_token,
    generate_api_key,
    generate_refresh_token,
    hash_token,
    verify_password,
)
from db_core.models.auth import ApiKey, Organization, RefreshToken, User
from shared_schemas.user import ApiKeyCreateRequest, TokenResponse, UserRegisterRequest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession


class AuthRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def get_user_by_email(self, email: str) -> User | None:
        result = await self.db.execute(
            select(User).where(User.email == email).where(User.deleted_at.is_(None))
        )
        return result.scalar_one_or_none()

    async def create_user(self, org_id: uuid.UUID, email: str, password_hash: str, first_name: str, last_name: str, role: str = "org_admin") -> User:
        user = User(
            id=uuid.uuid4(),
            org_id=org_id,
            email=email,
            password_hash=password_hash,
            first_name=first_name,
            last_name=last_name,
            role=role,
            is_active=True
        )
        self.db.add(user)
        await self.db.flush()
        return user

    async def create_org(self, name: str) -> Organization:
        org = Organization(id=uuid.uuid4(), name=name)
        self.db.add(org)
        await self.db.flush()
        return org

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        result = await self.db.execute(
            select(User)
            .where(User.id == user_id)
            .where(User.deleted_at.is_(None))
            .where(User.is_active.is_(True))
        )
        return result.scalar_one_or_none()

    async def create_refresh_token(
        self, user_id: uuid.UUID, ip_address: str | None, expire_days: int
    ) -> str:
        raw_token = generate_refresh_token()
        token = RefreshToken(
            user_id=user_id,
            token_hash=hash_token(raw_token),
            expires_at=datetime.now(timezone.utc) + timedelta(days=expire_days),
            ip_address=ip_address,
        )
        self.db.add(token)
        await self.db.flush()
        return raw_token

    async def get_refresh_token(self, raw_token: str) -> RefreshToken | None:
        result = await self.db.execute(
            select(RefreshToken)
            .where(RefreshToken.token_hash == hash_token(raw_token))
            .where(RefreshToken.revoked.is_(False))
            .where(RefreshToken.expires_at > datetime.now(timezone.utc))
        )
        return result.scalar_one_or_none()

    async def revoke_refresh_token(self, token_id: uuid.UUID) -> None:
        await self.db.execute(
            update(RefreshToken)
            .where(RefreshToken.id == token_id)
            .values(revoked=True)
        )

    async def revoke_all_user_tokens(self, user_id: uuid.UUID) -> None:
        await self.db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id)
            .values(revoked=True)
        )

    async def create_api_key(
        self,
        org_id: uuid.UUID,
        created_by: uuid.UUID,
        request: ApiKeyCreateRequest,
    ) -> tuple[ApiKey, str]:
        raw_key, prefix, key_hash = generate_api_key()
        expires_at = (
            datetime.now(timezone.utc) + timedelta(days=request.expires_days)
            if request.expires_days
            else None
        )
        api_key = ApiKey(
            org_id=org_id,
            created_by=created_by,
            name=request.name,
            key_hash=key_hash,
            prefix=prefix,
            scopes=request.scopes,
            expires_at=expires_at,
        )
        self.db.add(api_key)
        await self.db.flush()
        await self.db.refresh(api_key)
        return api_key, raw_key

    async def get_api_key_by_prefix(self, prefix: str) -> ApiKey | None:
        result = await self.db.execute(
            select(ApiKey)
            .where(ApiKey.prefix == prefix)
            .where(ApiKey.revoked.is_(False))
        )
        return result.scalar_one_or_none()


class AuthService:
    def __init__(self, repo: AuthRepository, settings: AuthSettings) -> None:
        self.repo = repo
        self.settings = settings

    async def register(self, request: UserRegisterRequest) -> User:
        existing = await self.repo.get_user_by_email(request.email)
        if existing:
            raise ValueError("User with this email already exists")

        # 1. Create Organization
        org = await self.repo.create_org(request.org_name)

        # 2. Create User as ORG_ADMIN
        from app.core.security import hash_password
        password_hash = hash_password(request.password)
        user = await self.repo.create_user(
            org.id, 
            request.email, 
            password_hash,
            first_name=request.first_name,
            last_name=request.last_name
        )
        
        await self.repo.db.commit()
        return user

    async def login(
        self, email: str, password: str, ip_address: str | None
    ) -> TokenResponse:
        user = await self.repo.get_user_by_email(email)
        if not user or not verify_password(password, user.password_hash):
            raise ValueError("Invalid credentials")
        if not user.is_active:
            raise PermissionError("Account is disabled")

        access_token = create_access_token(
            self.settings,
            subject=str(user.id),
            org_id=str(user.org_id),
            role=user.role,
            dealer_id=str(user.dealer_id) if user.dealer_id else None,
            client_id=str(user.client_id) if user.client_id else None,
        )
        refresh_token = await self.repo.create_refresh_token(
            user.id, ip_address, self.settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS
        )
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=self.settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    async def refresh(self, raw_refresh_token: str, ip_address: str | None) -> TokenResponse:
        token_rec = await self.repo.get_refresh_token(raw_refresh_token)
        if not token_rec:
            raise ValueError("Invalid or expired refresh token")

        user = await self.repo.get_user_by_id(token_rec.user_id)
        if not user:
            raise ValueError("User not found")

        # Rotate: revoke old token, issue new one
        await self.repo.revoke_refresh_token(token_rec.id)
        access_token = create_access_token(
            self.settings,
            subject=str(user.id),
            org_id=str(user.org_id),
            role=user.role,
            dealer_id=str(user.dealer_id) if user.dealer_id else None,
            client_id=str(user.client_id) if user.client_id else None,
        )
        new_refresh_token = await self.repo.create_refresh_token(
            user.id, ip_address, self.settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS
        )
        return TokenResponse(
            access_token=access_token,
            refresh_token=new_refresh_token,
            expires_in=self.settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    async def logout(self, raw_refresh_token: str) -> None:
        token_rec = await self.repo.get_refresh_token(raw_refresh_token)
        if token_rec:
            await self.repo.revoke_refresh_token(token_rec.id)
