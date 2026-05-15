from __future__ import annotations

from app.core.config import get_settings
from fastapi import Request
from slowapi import Limiter

settings = get_settings()


def get_ip(request: Request) -> str:
    """Respect X-Forwarded-For for testing and proxy environments."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


# Shared limiter instance for core-api
# In production, use Redis to share limits across nodes
limiter = Limiter(key_func=get_ip, default_limits=["100/minute"], storage_uri=settings.REDIS_URL)
