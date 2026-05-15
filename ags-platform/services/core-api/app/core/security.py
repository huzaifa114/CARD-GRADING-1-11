from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from app.core.config import CoreSettings
from jose import jwt


@lru_cache(maxsize=1)
def _load_public_key(path: str) -> str:
    return Path(path).read_text()


def decode_access_token(settings: CoreSettings, token: str) -> dict[str, Any]:
    """Validate and decode a JWT using the shared public key."""
    public_key = _load_public_key(settings.JWT_PUBLIC_KEY_PATH)
    return cast(
        dict[str, Any],
        jwt.decode(
            token,
            public_key,
            algorithms=[settings.JWT_ALGORITHM],
        ),
    )
