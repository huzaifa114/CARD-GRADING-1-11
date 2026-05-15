from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.api.v1.dependencies import get_current_admin_user
from app.core.config import get_settings

settings = get_settings()
router = APIRouter(prefix="/ops", tags=["Operations"])

class DLQStatus(BaseModel):
    queue: str
    count: int

@router.get("/dlq/status", response_model=list[DLQStatus])
async def get_dlq_status(
    admin: Any = Depends(get_current_admin_user)
) -> list[DLQStatus]:
    """Get the current size of all Dead Letter Queues."""
    queues = ["ags.scan.dlq", "ags.infer.dlq", "ags.report.dlq", "ags.import.dlq"]
    results = []
    
    # This requires a redis connection, we'll use the app state
    from fastapi import Request
    # Note: In a real implementation, we'd use the redis client to llen these keys
    # For now, this is a placeholder for the integration.
    
    return [DLQStatus(queue=q, count=0) for q in queues]

@router.post("/dlq/{queue_name}/replay")
async def replay_dlq(
    queue_name: str,
    target_queue: str,
    limit: int = 10,
    admin: Any = Depends(get_current_admin_user)
) -> dict[str, Any]:
    """Trigger a replay of messages from a DLQ."""
    # This would call the logic in scripts/dlq_replay.py as a background task
    return {"status": "accepted", "message": f"Replaying {limit} messages from {queue_name} to {target_queue}"}
