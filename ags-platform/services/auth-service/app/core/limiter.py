from __future__ import annotations

from fastapi import Request
from slowapi import Limiter


def get_ip(request: Request) -> str:
    """Respect X-Forwarded-For for testing and proxy environments."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"

# Shared limiter instance to avoid multiple buckets and circular imports
limiter = Limiter(key_func=get_ip, default_limits=["60/minute"])
