from __future__ import annotations

from contextlib import asynccontextmanager

import sentry_sdk
from app.api.v1.routes.auth import router as auth_router
from app.core.config import get_settings
from app.core.limiter import limiter
from db_core.session import create_engine, create_session_factory
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from observability.logging import configure_logging, configure_tracing, get_logger
from shared_schemas.common import ErrorResponse, HealthResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

logger = get_logger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(settings.SERVICE_NAME, settings.LOG_LEVEL)
    configure_tracing(settings.SERVICE_NAME, settings.OTEL_EXPORTER_OTLP_ENDPOINT)

    if settings.SENTRY_DSN:
        sentry_sdk.init(
            dsn=settings.SENTRY_DSN,
            traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,
            environment=settings.APP_ENV,
        )

    engine = create_engine(
        settings.DATABASE_URL,
        pool_size=settings.DATABASE_POOL_SIZE,
        max_overflow=settings.DATABASE_MAX_OVERFLOW,
    )
    app.state.session_factory = create_session_factory(engine)
    app.state.engine = engine
    logger.info("auth_service_started", env=settings.APP_ENV, version=settings.VERSION)
    yield
    await engine.dispose()
    logger.info("auth_service_stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="AGS Auth Service",
        version=settings.VERSION,
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/docs" if settings.APP_ENV != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    # FIX #9: attach limiter to app state and register 429 handler
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # CORS — approved origins only, no wildcard
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.get_cors_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    # Security + request-ID headers + Log Context
    @app.middleware("http")
    async def log_context_middleware(request: Request, call_next):
        import uuid as _uuid
        request_id = request.headers.get("X-Request-ID", str(_uuid.uuid4()))
        correlation_id = request.headers.get("X-Correlation-ID", request_id)

        from observability.logging import bind_context, clear_context
        bind_context(
            request_id=request_id,
            correlation_id=correlation_id,
            service=settings.SERVICE_NAME
        )

        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Correlation-ID"] = correlation_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            return response
        finally:
            clear_context()

    app.include_router(auth_router, prefix="/api/v1")

    @app.get("/health/live", response_model=HealthResponse, tags=["Health"])
    async def health_live() -> HealthResponse:
        """Liveness probe: heartbeat."""
        return HealthResponse(
            status="ok",
            service=settings.SERVICE_NAME,
            version=settings.VERSION,
        )

    @app.get("/health/ready", response_model=HealthResponse, tags=["Health"])
    async def health_ready(request: Request) -> HealthResponse:
        """Readiness probe: deep check of dependencies."""
        checks = {}
        status = "ok"

        # 1. Database
        try:
            async with request.app.state.session_factory() as session:
                from sqlalchemy import text
                await session.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as e:
            logger.error("health_check_failed", dependency="database", error=str(e))
            checks["database"] = "fail"
            status = "error"

        return JSONResponse(
            status_code=200 if status == "ok" else 503,
            content=HealthResponse(
                status=status,
                service=settings.SERVICE_NAME,
                version=settings.VERSION,
                checks=checks,
            ).model_dump(mode="json"),
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled_exception", error=str(exc), path=str(request.url))
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ErrorResponse(
                error="internal_server_error",
                message="An unexpected error occurred. Please try again later.",
                request_id=request.headers.get("X-Request-ID", "unknown"),
            ).model_dump(mode="json"),
        )

    from prometheus_fastapi_instrumentator import Instrumentator
    Instrumentator().instrument(app).expose(app)

    return app


app = create_app()
