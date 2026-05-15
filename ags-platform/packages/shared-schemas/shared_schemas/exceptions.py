from __future__ import annotations

from typing import Any, Optional


class AGSException(Exception):
    """Base exception for all AGS platform errors."""

    def __init__(
        self,
        message: str,
        error_code: str = "internal_error",
        status_code: int = 500,
        details: Optional[dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.details = details or {}


class NotFoundException(AGSException):
    def __init__(self, message: str, details: Optional[dict[str, Any]] = None):
        super().__init__(message, "not_found", 404, details)


class UnauthorizedException(AGSException):
    def __init__(self, message: str = "Unauthorized", details: Optional[dict[str, Any]] = None):
        super().__init__(message, "unauthorized", 401, details)


class ForbiddenException(AGSException):
    def __init__(self, message: str = "Forbidden", details: Optional[dict[str, Any]] = None):
        super().__init__(message, "forbidden", 403, details)


class ValidationException(AGSException):
    def __init__(self, message: str, details: Optional[dict[str, Any]] = None):
        super().__init__(message, "validation_error", 422, details)


class ConflictException(AGSException):
    def __init__(self, message: str, details: Optional[dict[str, Any]] = None):
        super().__init__(message, "conflict", 409, details)


class BadRequestException(AGSException):
    def __init__(self, message: str, details: Optional[dict[str, Any]] = None):
        super().__init__(message, "bad_request", 400, details)
