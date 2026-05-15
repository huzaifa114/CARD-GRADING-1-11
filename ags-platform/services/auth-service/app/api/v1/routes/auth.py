from app.api.v1.dependencies import CurrentUser, get_current_user, get_db, require_roles
from app.core.config import AuthSettings, get_settings
from app.core.limiter import limiter
from app.domain.auth.service import AuthRepository, AuthService
from db_core.models.auth import User
from fastapi import APIRouter, Depends, HTTPException, Request, status
from shared_schemas.enums import UserRole
from shared_schemas.user import (
    ApiKeyCreateRequest,
    ApiKeyResponse,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
    UserOut,
    UserRegisterRequest,
)
from sqlalchemy.ext.asyncio import AsyncSession

# Re-export to globals to aid Pydantic/FastAPI inspection in some environments
globals()["UserRegisterRequest"] = UserRegisterRequest
globals()["UserOut"] = UserOut
globals()["LoginRequest"] = LoginRequest
globals()["TokenResponse"] = TokenResponse
globals()["RefreshRequest"] = RefreshRequest
globals()["ApiKeyCreateRequest"] = ApiKeyCreateRequest
globals()["ApiKeyResponse"] = ApiKeyResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _make_service(
    db: AsyncSession = Depends(get_db),
    settings: AuthSettings = Depends(get_settings),
) -> AuthService:
    return AuthService(repo=AuthRepository(db), settings=settings)


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new organization and admin user",
)
@limiter.limit("5/minute")
async def register(
    request: Request,
    body: UserRegisterRequest,
    service: AuthService = Depends(_make_service),
) -> UserOut:
    try:
        user = await service.register(body)
        return UserOut(
            id=user.id,
            org_id=user.org_id,
            email=user.email,
            role=UserRole(user.role),
            is_active=user.is_active,
            first_name=user.first_name,
            last_name=user.last_name,
            created_at=user.created_at,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate with email and password",
)
# FIX #9: stricter rate limit on login endpoint
@limiter.limit("10/minute")
async def login(
    request: Request,
    body: LoginRequest,
    service: AuthService = Depends(_make_service),
) -> TokenResponse:
    ip = request.client.host if request.client else None
    try:
        return await service.login(body.email, body.password, ip)
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))


@router.post(
    "/refresh",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Rotate refresh token and issue new access token",
)
@limiter.limit("30/minute")
async def refresh(
    request: Request,
    body: RefreshRequest,
    service: AuthService = Depends(_make_service),
) -> TokenResponse:
    ip = request.client.host if request.client else None
    try:
        return await service.refresh(body.refresh_token, ip)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke refresh token and invalidate session",
)
async def logout(
    body: RefreshRequest,
    service: AuthService = Depends(_make_service),
) -> None:
    await service.logout(body.refresh_token)


@router.get(
    "/me",
    response_model=UserOut,
    summary="Get current authenticated user from database",
)
async def me(
    current_user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    """Fetch real user from DB — never uses placeholder data."""
    repo = AuthRepository(db)
    user: User | None = await repo.get_user_by_id(current_user.id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return UserOut(
        id=user.id,
        org_id=user.org_id,
        email=user.email,
        role=UserRole(user.role),
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.post(
    "/api-keys",
    response_model=ApiKeyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an API key for the authenticated org",
    dependencies=[Depends(require_roles(UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN))],
)
async def create_api_key(
    body: ApiKeyCreateRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApiKeyResponse:
    repo = AuthRepository(db)
    api_key, raw_key = await repo.create_api_key(current_user.org_id, current_user.id, body)
    return ApiKeyResponse(
        id=api_key.id,
        name=api_key.name,
        prefix=api_key.prefix,
        key=raw_key,
        scopes=api_key.scopes or [],
        expires_at=api_key.expires_at,
        created_at=api_key.created_at,
    )
