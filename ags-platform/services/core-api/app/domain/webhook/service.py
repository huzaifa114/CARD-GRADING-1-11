from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from typing import Any, Optional

import httpx
from observability.logging import get_logger

logger = get_logger(__name__)


class WebhookService:
    def __init__(
        self,
        callback_url: Optional[str],
        secret: str,
        enabled: bool = True,
    ):
        self.callback_url = callback_url
        self.secret = secret
        self.enabled = enabled and bool(callback_url)

    async def trigger(
        self,
        event_type: str,
        payload: dict[str, Any],
        idempotency_key: Optional[str] = None,
    ) -> bool:
        """
        Sends a signed HMAC-SHA256 callback to the configured NestJS URL.
        Retries with exponential backoff if it fails.
        """
        if not self.enabled or not self.callback_url:
            return False

        callback_id = str(uuid.uuid4())
        timestamp = str(int(time.time()))

        # Prepare payload
        body = {
            "event": event_type,
            "payload": payload,
            "callback_id": callback_id,
            "timestamp": timestamp,
        }
        json_body = json.dumps(body)

        # Sign payload
        signature = hmac.new(self.secret.encode(), json_body.encode(), hashlib.sha256).hexdigest()

        headers = {
            "Content-Type": "application/json",
            "X-AGS-Signature": signature,
            "X-AGS-Timestamp": timestamp,
            "X-AGS-Callback-ID": callback_id,
        }
        if idempotency_key:
            headers["X-Idempotency-Key"] = idempotency_key

        # Retry logic
        max_retries = 3
        backoff = 1.0

        async with httpx.AsyncClient(timeout=10.0) as client:
            for attempt in range(max_retries):
                try:
                    response = await client.post(
                        self.callback_url, content=json_body, headers=headers
                    )
                    if response.is_success:
                        logger.info(
                            "webhook_sent",
                            event=event_type,
                            callback_id=callback_id,
                            attempt=attempt + 1,
                        )
                        return True

                    logger.warning(
                        "webhook_failed_status",
                        event=event_type,
                        status=response.status_code,
                        attempt=attempt + 1,
                    )
                except Exception as e:
                    logger.warning(
                        "webhook_failed_exception",
                        event=event_type,
                        error=str(e),
                        attempt=attempt + 1,
                    )

                if attempt < max_retries - 1:
                    await asyncio.sleep(backoff)
                    backoff *= 2

        return False


import asyncio  # Needed for sleep
