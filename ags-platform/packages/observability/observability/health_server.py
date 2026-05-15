from __future__ import annotations

import threading
from typing import Any, Callable

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel


class HealthStatus(BaseModel):
    status: str
    service: str
    checks: dict[str, str] | None = None


def start_health_server(
    service_name: str,
    port: int = 8080,
    live_check: Callable[[], bool] = lambda: True,
    ready_check: Callable[[], dict[str, str]] = lambda: {"status": "ok"},
) -> None:
    """Start a minimal FastAPI server for K8s health probes in a background thread."""
    app = FastAPI()

    @app.get("/health/live")
    async def live():
        if live_check():
            return {"status": "ok", "service": service_name}
        return {"status": "error", "service": service_name}

    @app.get("/health/ready")
    async def ready():
        checks = ready_check()
        is_ok = all(v == "ok" for v in checks.values())
        return HealthStatus(
            status="ok" if is_ok else "error",
            service=service_name,
            checks=checks
        )

    @app.get("/metrics")
    async def metrics():
        from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
        from fastapi import Response
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    def run():
        uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
