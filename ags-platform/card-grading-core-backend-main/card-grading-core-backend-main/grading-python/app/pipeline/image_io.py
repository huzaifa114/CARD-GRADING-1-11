"""Image fetch + decode for the grading worker."""

from __future__ import annotations

import httpx
import numpy as np
import cv2


async def download_image_bgr(url: str) -> np.ndarray:
    async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
        r = await client.get(url)
        r.raise_for_status()
        data = np.frombuffer(r.content, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image bytes as BGR")
    return img
