import uuid
from collections.abc import AsyncGenerator, Callable
from typing import Any, Optional

from app.core.config import CoreSettings, get_settings
from app.core.security import decode_access_token
from db_core.session import inject_rls_context
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from shared_schemas.enums import UserRole
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from storage_client.client import StorageClient


class CommonQueryParams:
    """Standardized pagination, sorting, and basic filtering."""

    def __init__(
        self,
        page: int = 1,
        size: int = 50,
        sort_by: Optional[str] = "created_at",
        order: str = "desc",
        q: Optional[str] = None,
    ):
        self.limit = max(1, min(100, size))
        self.offset = (max(1, page) - 1) * self.limit
        self.sort_by = sort_by
        self.order = order
        self.q = q


bearer_scheme = HTTPBearer(auto_error=False)


# ── Current user ──────────────────────────────────────────────


class CurrentUser:
    __slots__ = ("id", "org_id", "role", "dealer_id", "client_id")

    def __init__(
        self,
        id: uuid.UUID,
        org_id: uuid.UUID,
        role: UserRole,
        dealer_id: Optional[uuid.UUID] = None,
        client_id: Optional[uuid.UUID] = None,
    ) -> None:  # noqa: A002
        self.id = id
        self.org_id = org_id
        self.role = role
        self.dealer_id = dealer_id
        self.client_id = client_id


# ── DB session dependency with RLS ────────────────────────────


async def get_db(
    request: Request,
    user: Optional[CurrentUser] = Depends(lambda: None),  # Optional if we need DB without user
) -> AsyncGenerator[AsyncSession, None]:
    """
    Managed DB session. If a user is present, injects org_id into
    PostgreSQL session.info for RLS policy enforcement.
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


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    settings: CoreSettings = Depends(get_settings),
) -> CurrentUser:
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization token",
        )
    try:
        payload = decode_access_token(settings, credentials.credentials)
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    return CurrentUser(
        uuid.UUID(payload["sub"]),
        uuid.UUID(payload["org_id"]),
        UserRole(payload["role"]),
        dealer_id=uuid.UUID(payload["dealer_id"]) if payload.get("dealer_id") else None,
        client_id=uuid.UUID(payload["client_id"]) if payload.get("client_id") else None,
    )


def require_roles(*roles: UserRole) -> Callable[..., Any]:
    async def guard(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not permitted",
            )
        return user

    return guard


async def get_current_admin_user(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if user.role not in (UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative privileges required",
        )
    return user


# ── Authenticated Identity (JWT or Service Token) ──────────────────


async def get_authenticated_identity(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    x_service_token: Optional[str] = Header(None, alias="X-Service-Token"),
    x_org_id: Optional[str] = Header(None, alias="X-Organization-ID"),
    settings: CoreSettings = Depends(get_settings),
) -> CurrentUser:
    """
    Identity provider that accepts EITHER a valid JWT OR a valid Service Token.
    When using a Service Token, X-Organization-ID is required for RLS context.
    """
    # 1. Try JWT
    if credentials:
        try:
            payload = decode_access_token(settings, credentials.credentials)
            return CurrentUser(
                uuid.UUID(payload["sub"]),
                uuid.UUID(payload["org_id"]),
                UserRole(payload["role"]),
                dealer_id=uuid.UUID(payload["dealer_id"]) if payload.get("dealer_id") else None,
                client_id=uuid.UUID(payload["client_id"]) if payload.get("client_id") else None,
            )
        except Exception:
            # If JWT was provided but is invalid, we might still want to check service token
            # but usually it's an error. However, we'll continue to check service token below.
            pass

    # 2. Try Service Token
    if x_service_token:
        # Constant-time comparison
        if hmac.compare_digest(x_service_token, settings.INTERNAL_SERVICE_SECRET):
            if not x_org_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="X-Organization-ID header is required when using Service Token",
                )
            try:
                org_uuid = uuid.UUID(x_org_id)
            except ValueError:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid X-Organization-ID format",
                )

            return CurrentUser(
                id=uuid.UUID("00000000-0000-0000-0000-000000000000"),
                org_id=org_uuid,
                role=UserRole.SUPER_ADMIN,
            )
        from observability.logging import get_logger

        logger = get_logger(__name__)
        logger.warning(
            "security_violation_service_token_identity",
            path=request.url.path,
            client_ip=request.client.host if request.client else "unknown",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid service token",
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated: provide valid Authorization header or X-Service-Token",
    )


# ── Service Token Dependency (Legacy / Specific) ──────────────────


async def get_service_token(
    request: Request,
    x_service_token: Optional[str] = Header(None, alias="X-Service-Token"),
    settings: CoreSettings = Depends(get_settings),
) -> str:
    """
    Validates the internal service token strictly.
    Failure triggers a security audit log and 401 response.
    """
    if not x_service_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing service token",
        )

    # Use constant-time comparison to prevent timing attacks
    if not hmac.compare_digest(x_service_token, settings.INTERNAL_SERVICE_SECRET):
        from observability.logging import get_logger

        logger = get_logger(__name__)
        logger.warning(
            "security_violation_service_token",
            path=request.url.path,
            client_ip=request.client.host if request.client else "unknown",
            user_agent=request.headers.get("User-Agent"),
        )

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid service token",
        )
    return x_service_token


import hmac

# ── Scoped DB session (Enforces RLS) ──────────────────────────


async def get_scoped_db(
    session: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_authenticated_identity),
) -> AsyncGenerator[AsyncSession, None]:
    """
    This is the primary DB dependency for Core API.
    It MANDATES a user and injects their org_id for RLS.
    """
    # 1. Set session.info (application-level awareness)
    inject_rls_context(
        session,
        str(user.org_id),
        str(user.dealer_id) if user.dealer_id else None,
        str(user.client_id) if user.client_id else None,
    )

    # 2. Enforce RLS at DB-level via set_config
    await session.execute(
        text("SELECT set_config('app.current_org_id', :org_id, true)"), {"org_id": str(user.org_id)}
    )
    if user.dealer_id:
        await session.execute(
            text("SELECT set_config('app.current_dealer_id', :dealer_id, true)"),
            {"dealer_id": str(user.dealer_id)},
        )
    if user.client_id:
        await session.execute(
            text("SELECT set_config('app.current_client_id', :client_id, true)"),
            {"client_id": str(user.client_id)},
        )

    yield session


# ── Storage & Queue Clients ───────────────────────────────────


def get_storage(request: Request) -> StorageClient:
    return request.app.state.storage


class QueueStub:
    """No-op queue stub for tests and local dev without Redis."""

    async def dispatch_scan(self, scan_id: uuid.UUID, org_id: uuid.UUID) -> None:
        pass

    # Legacy name kept for backward compat
    async def dispatch_scan_validated(self, scan_id: uuid.UUID, org_id: uuid.UUID) -> None:
        pass

    async def dispatch_inference(
        self, scan_id: uuid.UUID, org_id: uuid.UUID, model_version_id: str = None
    ) -> None:
        pass

    async def enqueue(
        self,
        task_name: str,
        args: list[Any] = None,
        kwargs: dict[str, Any] = None,
        queue: str = "default",
    ) -> None:
        pass


class RealQueueClient:
    """
    Production queue client for Phase 4.
    Dispatches scan_worker.tasks.process_scan via Celery send_task.
    """

    def __init__(self, broker_url: str, result_backend: str) -> None:
        from celery import Celery  # noqa: PLC0415

        self._celery = Celery(broker=broker_url, backend=result_backend)
        self._celery.conf.update(
            task_serializer="json",
            result_serializer="json",
            accept_content=["json"],
            broker_connection_retry_on_startup=True,
        )

    async def dispatch_scan(self, scan_id: uuid.UUID, org_id: uuid.UUID) -> None:
        """
        Send process_scan task to ags.scan queue.
        Fire-and-forget — result tracked by Celery / Flower.
        """
        self._celery.send_task(
            "scan_worker.tasks.process_scan",
            args=[str(scan_id), str(org_id)],
            queue="ags.scan",
        )

    # Legacy alias
    async def dispatch_scan_validated(self, scan_id: uuid.UUID, org_id: uuid.UUID) -> None:
        await self.dispatch_scan(scan_id, org_id)

    async def dispatch_inference(
        self, scan_id: uuid.UUID, org_id: uuid.UUID, model_version_id: str = None
    ) -> None:
        """Send run_inference task to ags.infer queue."""
        self._celery.send_task(
            "inference_worker.tasks.run_inference",
            args=[str(scan_id), str(org_id), model_version_id],
            queue="ags.infer",
        )

    async def enqueue(
        self,
        task_name: str,
        args: list[Any] = None,
        kwargs: dict[str, Any] = None,
        queue: str = "default",
    ) -> None:
        """Generic task dispatcher."""
        self._celery.send_task(
            task_name,
            args=args or [],
            kwargs=kwargs or {},
            queue=queue,
        )


def get_redis(request: Request) -> Any:
    return request.app.state.redis


def get_queue(request: Request) -> Any:
    return request.app.state.queue  # type: ignore[no-any-return]
