from __future__ import annotations

import math
from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field


class AGSBaseModel(BaseModel):
    """Base model for all AGS DTOs — strict mode, no extras."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=True,
        use_enum_values=True,
    )


T = TypeVar("T")


class PaginatedResponse(AGSBaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int

    @classmethod
    def build(cls, items: list[T], total: int, page: int, page_size: int) -> PaginatedResponse[T]:
        return cls(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            pages=math.ceil(total / page_size) if page_size else 1,
        )


class ErrorResponse(AGSBaseModel):
    error: str
    message: str
    request_id: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class HealthResponse(AGSBaseModel):
    status: str = "ok"
    service: str
    version: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    checks: dict[str, str] | None = None
