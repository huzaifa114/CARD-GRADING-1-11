from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.pipeline.image_io import download_image_bgr
from app.pipeline.scoring import scores_from_bgr

logger = logging.getLogger("grading-python")

app = FastAPI(title="Card grading worker", version="0.3.0")

_jobs: dict[str, dict[str, Any]] = {}


class CreateJobBody(BaseModel):
    grading_job_id: str = Field(..., description="NestJS GradingJob.id")
    card_id: str
    image_url: str
    callback_url: str
    callback_secret: str
    metadata: dict[str, Any] = Field(default_factory=dict)


async def _run_cv_and_callback(
    python_job_id: str,
    nest_job_id: str,
    card_id: str,
    image_url: str,
    callback_url: str,
    callback_secret: str,
    metadata: dict[str, Any],
) -> None:
    try:
        await asyncio.sleep(0.3)
        img = await download_image_bgr(image_url)
        scores = scores_from_bgr(img)
        payload = {
            "gradingJobId": nest_job_id,
            "status": "COMPLETED",
            "scores": scores,
            "artifacts": {
                "pdfUrl": None,
                "csvUrl": None,
                "heatmapUrl": None,
            },
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(
                callback_url,
                json=payload,
                headers={"X-Grading-Callback-Secret": callback_secret},
            )
            r.raise_for_status()
        _jobs[python_job_id]["status"] = "COMPLETED"
        logger.info("CV grading + callback ok for nest job %s card %s", nest_job_id, card_id)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Job failed for nest job %s: %s", nest_job_id, exc)
        _jobs[python_job_id]["status"] = "FAILED"
        _jobs[python_job_id]["error"] = str(exc)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "grading-python"}


@app.post("/v1/jobs")
async def create_job(body: CreateJobBody) -> dict[str, str]:
    """Enqueue grading work. Access control is at the network / Nest layer (do not expose this URL publicly)."""
    python_job_id = str(uuid.uuid4())
    _jobs[python_job_id] = {
        "status": "QUEUED",
        "nest_job_id": body.grading_job_id,
        "card_id": body.card_id,
    }

    asyncio.create_task(
        _run_cv_and_callback(
            python_job_id,
            body.grading_job_id,
            body.card_id,
            body.image_url,
            body.callback_url,
            body.callback_secret,
            body.metadata,
        )
    )

    return {"python_job_id": python_job_id, "status": "QUEUED"}


@app.get("/v1/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Unknown job")
    return {"pythonJobId": job_id, "status": job.get("status", "QUEUED")}
