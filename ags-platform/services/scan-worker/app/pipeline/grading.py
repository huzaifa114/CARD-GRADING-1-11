from __future__ import annotations

import logging
import uuid
from decimal import Decimal
from typing import Any

from db_core.models.scan import GradingResult
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def persist_grading_result(
    session: Session,
    scan_id: uuid.UUID,
    org_id: uuid.UUID,
    output: GradingOutput,
    grading_ver: str,
    is_ai_graded: bool = False,
) -> GradingResult:
    """
    Persist GradingResult to Postgres within the caller's transaction.
    """
    result = GradingResult(
        id=uuid.uuid4(),
        scan_id=scan_id,
        org_id=org_id,
        final_grade=Decimal(str(output.final_grade)),
        centering_score=Decimal(str(output.centering_score)),
        edge_score=Decimal(str(output.edge_score)),
        corner_score=Decimal(str(output.corner_score)),
        surface_score=Decimal(str(output.surface_score)),
        confidence=Decimal(str(output.confidence)),
        is_ai_graded=is_ai_graded,
        grading_profile=grading_ver,
        weights_json=output.weights_json,
        metrics_json=output.metrics_json,
    )
    session.add(result)
    logger.info(
        "grading_result_persisted",
        extra={
            "scan_id": str(scan_id),
            "final_grade": output.final_grade,
            "is_ai_graded": False,
        },
    )
    return result


from grading_engine.engine import GradingOutput, run_rule_based_grading, compute_weighted_grade


def run(
    centering_score: float,
    edge_score: float,
    corner_score: float,
    surface_score: float,
    centering_metrics: dict[str, Any],
    edge_metrics: dict[str, Any],
    corner_metrics: dict[str, Any],
    surface_metrics: dict[str, Any],
    profile_name: str = "balanced",
) -> GradingOutput:
    """
    Compute weighted final grade using the shared grading engine.
    """
    return run_rule_based_grading(
        centering_score=centering_score,
        edge_score=edge_score,
        corner_score=corner_score,
        surface_score=surface_score,
        profile_name=profile_name,
        centering_metrics=centering_metrics,
        edge_metrics=edge_metrics,
        corner_metrics=corner_metrics,
        surface_metrics=surface_metrics,
    )
