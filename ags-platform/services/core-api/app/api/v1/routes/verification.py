from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from app.api.v1.dependencies import get_db
from app.core.exceptions import AGSException, NotFoundException
from app.core.limiter import get_ip, limiter
from db_core.models import AuditLog, Card, Report, Scan
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/verification", tags=["Verification"])


class VerificationOut(BaseModel):
    report_id: uuid.UUID
    verification_code: str
    card_name: str
    year: str
    final_grade: float
    issued_at: Optional[datetime]
    report_hash: str
    verification_status: str


@router.get("/reports/{verification_code}", response_model=VerificationOut)
@limiter.limit("10/minute")
async def verify_report(
    verification_code: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> VerificationOut:
    """Publicly verify a report by its verification code with abuse protection."""

    # 1. Advanced Abuse Protection (Redis-backed failure tracking)
    client_ip = get_ip(request)
    redis = request.app.state.redis
    failure_key = f"verify_fail:{client_ip}"

    # Check if IP is blocked
    failures = await redis.get(failure_key)
    if failures and int(failures) >= 5:
        # Structured security log (observability)
        from observability.logging import get_logger

        get_logger(__name__).warning(
            "verification_brute_force_blocked", ip=client_ip, code=verification_code
        )
        raise AGSException(
            status_code=429,
            error_code="too_many_failures",
            message="Too many invalid attempts. IP blocked for 1 hour.",
        )

    # 2. Query Report
    query = (
        select(Report, Scan, Card)
        .join(Scan, Report.scan_id == Scan.id)
        .outerjoin(Card, Scan.card_id == Card.id)
        .where(Report.verification_code == verification_code)
    )
    result = await db.execute(query)
    row = result.first()

    if not row:
        # Increment failure count in Redis (TTL 1 hour)
        await redis.incr(failure_key)
        await redis.expire(failure_key, 3600)

        # Audit failed verification attempt
        audit_fail = AuditLog(
            id=uuid.uuid4(),
            action="verification_failed",
            entity_type="verification",
            after_json={"code": verification_code, "ip": client_ip, "reason": "invalid_code"},
            created_at=datetime.now(timezone.utc),
        )
        db.add(audit_fail)
        await db.commit()
        raise NotFoundException("Report not found or invalid verification code")

    report, scan, card = row

    # 3. Fetch Grading Result
    from db_core.models.scan import GradingResult

    grade_query = select(GradingResult).where(GradingResult.id == report.grading_result_id)
    grade = (await db.execute(grade_query)).scalar_one_or_none()

    # 4. Audit Successful Verification
    audit_success = AuditLog(
        id=uuid.uuid4(),
        org_id=report.org_id,
        action="verification_accessed",
        entity_type="report",
        entity_id=report.id,
        after_json={"ip": client_ip},
        created_at=datetime.now(timezone.utc),
    )
    db.add(audit_success)
    await db.commit()

    return VerificationOut(
        report_id=report.id,
        verification_code=report.verification_code,
        card_name=card.player_name if card else "Unknown Card",
        year=str(card.year) if card and card.year else "",
        final_grade=float(grade.final_grade) if grade else 0.0,
        issued_at=report.generated_at,
        report_hash=report.report_hash or "",
        verification_status="verified" if report.report_status == "completed" else "unverified",
    )
