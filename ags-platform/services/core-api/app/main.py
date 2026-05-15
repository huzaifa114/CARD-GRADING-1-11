from __future__ import annotations

import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any, Callable

import redis.asyncio as aioredis
from db_core.session import create_engine, create_session_factory
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from observability.logging import configure_logging, configure_tracing, get_logger
from shared_schemas.common import ErrorResponse, HealthResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException
from storage_client.client import StorageClient

from app.api.v1.dependencies import RealQueueClient
from app.api.v1.routes.admin import router as admin_router
from app.api.v1.routes.cards import router as card_router
from app.api.v1.routes.dashboard import router as dashboard_router
from app.api.v1.routes.exports import router as export_router
from app.api.v1.routes.grading import router as grading_router
from app.api.v1.routes.metadata_imports import router as metadata_import_router
from app.api.v1.routes.ops import router as ops_router
from app.api.v1.routes.reports import router as report_router
from app.api.v1.routes.scans import router as scan_router
from app.api.v1.routes.submissions import router as submission_router
from app.api.v1.routes.uploads import router as upload_router
from app.api.v1.routes.verification import router as verification_router
from app.core.config import get_settings
from app.core.exceptions import AGSException
from app.core.limiter import limiter

logger = get_logger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # 1. Logging & Tracing
    configure_logging(service_name=settings.SERVICE_NAME, log_level=settings.LOG_LEVEL)
    configure_tracing(
        service_name=settings.SERVICE_NAME,
        otlp_endpoint=settings.OTEL_EXPORTER_OTLP_ENDPOINT,
    )

    # 2. Database
    engine = create_engine(
        settings.DATABASE_URL,
        pool_size=settings.DATABASE_POOL_SIZE,
        max_overflow=settings.DATABASE_MAX_OVERFLOW,
    )
    app.state.session_factory = create_session_factory(engine)

    # 3. Storage (MinIO/S3)
    storage = StorageClient(
        endpoint_url=settings.S3_ENDPOINT_URL,
        access_key=settings.S3_ACCESS_KEY,
        secret_key=settings.S3_SECRET_KEY,
        use_ssl=settings.S3_USE_SSL,
    )
    await storage.ensure_buckets()
    app.state.storage = storage

    # 4. Redis — used for SSE Pub/Sub
    redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)  # type: ignore[no-untyped-call]
    app.state.redis = redis_client

    # 5. Queue — Phase 4: real Celery dispatch to scan-worker
    app.state.queue = RealQueueClient(
        broker_url=settings.CELERY_BROKER_URL,
        result_backend=settings.CELERY_RESULT_BACKEND,
    )

    logger.info("core_api_started", env=settings.APP_ENV, version=settings.VERSION)
    yield

    await redis_client.aclose()
    await engine.dispose()
    logger.info("core_api_stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        lifespan=lifespan,
    )

    # Rate Limiting
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    # CORS — explicit allowlist; no wildcard headers
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS.split(","),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Service-Token", "X-Organization-ID", "X-Correlation-ID"],
    )

    # Security Headers + Request-ID propagation + Log Context
    @app.middleware("http")
    async def log_context_middleware(request: Request, call_next: Callable[..., Any]) -> Any:
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        correlation_id = request.headers.get("X-Correlation-ID", request_id)
        org_id = request.headers.get("X-Org-ID", "unknown")

        from observability.logging import bind_context, clear_context
        bind_context(
            request_id=request_id,
            correlation_id=correlation_id,
            org_id=org_id,
            service=settings.SERVICE_NAME
        )

        try:
            start_time = time.perf_counter()
            response = await call_next(request)
            process_time = time.perf_counter() - start_time
            
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Correlation-ID"] = correlation_id
            response.headers["X-Process-Time"] = str(process_time)
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            
            return response
        finally:
            clear_context()

    # Routes
    app.include_router(upload_router, prefix="/api/v1")
    app.include_router(scan_router, prefix="/api/v1")
    app.include_router(card_router, prefix="/api/v1")
    app.include_router(submission_router, prefix="/api/v1")
    app.include_router(report_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/api/v1")
    app.include_router(grading_router, prefix="/api/v1")
    app.include_router(metadata_import_router, prefix="/api/v1")
    app.include_router(dashboard_router, prefix="/api/v1")
    app.include_router(verification_router, prefix="/api/v1")
    app.include_router(export_router, prefix="/api/v1")
    app.include_router(ops_router, prefix="/api/v1")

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

        # 1. Redis
        try:
            await request.app.state.redis.ping()
            checks["redis"] = "ok"
        except Exception as e:
            logger.error("health_check_failed", dependency="redis", error=str(e))
            checks["redis"] = "fail"
            status = "error"

        # 2. Database
        try:
            async with request.app.state.session_factory() as session:
                from sqlalchemy import text
                await session.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as e:
            logger.error("health_check_failed", dependency="database", error=str(e))
            checks["database"] = "fail"
            status = "error"

        # 3. Storage
        try:
            # Simple check if client is initialized
            if request.app.state.storage:
                checks["storage"] = "ok"
            else:
                checks["storage"] = "fail"
                status = "error"
        except Exception as e:
            logger.error("health_check_failed", dependency="storage", error=str(e))
            checks["storage"] = "fail"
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

    @app.exception_handler(AGSException)
    @app.exception_handler(StarletteHTTPException)
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = request.headers.get("X-Request-ID", "unknown")

        if isinstance(exc, AGSException):
            return JSONResponse(
                status_code=exc.status_code,
                content=ErrorResponse(
                    error=exc.error_code,
                    message=exc.message,
                    request_id=request_id,
                ).model_dump(mode="json"),
            )

        if isinstance(exc, StarletteHTTPException):
            return JSONResponse(
                status_code=exc.status_code,
                content=ErrorResponse(
                    error="not_found" if exc.status_code == 404 else "http_error",
                    message=exc.detail,
                    request_id=request_id,
                ).model_dump(mode="json"),
            )

        logger.error(
            "unhandled_exception", error=str(exc), path=request.url.path, request_id=request_id
        )
        # Production: mask internal details
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ErrorResponse(
                error="internal_server_error",
                message="An unexpected error occurred. Please contact support with the request ID.",
                request_id=request_id,
            ).model_dump(mode="json"),
        )

    from prometheus_fastapi_instrumentator import Instrumentator
    Instrumentator().instrument(app).expose(app)

    return app


app = create_app()
