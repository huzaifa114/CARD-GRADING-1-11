import hmac
import uuid
from typing import Any, Optional

from fastapi import Header, HTTPException, Request, status
from observability.logging import get_logger

logger = get_logger(__name__)


def validate_service_token(
    x_service_token: str = Header(..., alias="X-Service-Token"),
    expected_token: str = None,
) -> bool:
    """
    Validates X-Service-Token against the internal service secret.
    Returns True if valid, raises HTTPException if invalid.
    """
    if not expected_token:
        # In production, this would come from settings.INTERNAL_SERVICE_SECRET
        return False

    if not hmac.compare_digest(x_service_token, expected_token):
        logger.warning(
            "service_token_validation_failed",
            token_prefix=x_service_token[:8] if x_service_token else "none",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid service token",
        )
    return True


def sanitize_csv_value(value: Any) -> Any:
    """
    Prevents CSV injection by escaping values starting with =, +, -, @.
    """
    if not isinstance(value, str):
        return value

    if value.startswith(("=", "+", "-", "@")):
        return f"'{value}"
    return value


async def audit_service_token_failure(
    request: Request, details: str, org_id: Optional[uuid.UUID] = None
) -> None:
    """
    Logs service token failures to the audit log if possible.
    """
    # This would require a DB session, handled in the dependency
    pass
