from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field


class SystemEvent(BaseModel):
    """
    Standardized event schema for all internal and external notifications.
    """
    event: str = Field(..., description="Unique event name (e.g., grading_completed)")
    entity_type: str = Field(..., description="The type of entity this event relates to (e.g., scan, job)")
    entity_id: str = Field(..., description="The UUID of the entity")
    org_id: str = Field(..., description="Organization context for multi-tenancy")
    dealer_id: Optional[str] = None
    client_id: Optional[str] = None
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    payload: dict[str, Any] = Field(default_factory=dict)
    correlation_id: Optional[str] = None

    @classmethod
    def create(
        cls,
        event: str,
        entity_type: str,
        entity_id: uuid.UUID | str,
        org_id: uuid.UUID | str,
        payload: dict[str, Any],
        dealer_id: Optional[uuid.UUID | str] = None,
        client_id: Optional[uuid.UUID | str] = None,
        correlation_id: Optional[uuid.UUID | str] = None,
    ) -> SystemEvent:
        return cls(
            event=event,
            entity_type=entity_type,
            entity_id=str(entity_id),
            org_id=str(org_id),
            dealer_id=str(dealer_id) if dealer_id else None,
            client_id=str(client_id) if client_id else None,
            payload=payload,
            correlation_id=str(correlation_id) if correlation_id else None,
        )
