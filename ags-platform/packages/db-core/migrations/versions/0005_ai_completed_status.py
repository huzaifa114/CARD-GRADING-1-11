"""Add ai_completed status to scans.

Revision ID: 0005_ai_completed_status
Revises: 0004_keyence_metadata
Create Date: 2026-05-11 11:47:00.000000

"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0005_ai_completed_status"
down_revision = "0004_keyence_metadata"
branch_labels = None
depends_on = None

VALID_SCAN_STATUSES = (
    "'uploaded','validated','queued','preprocessing',"
    "'aligned','inferencing','ai_completed','ai_failed','grading','reviewed','completed','failed'"
)

def upgrade() -> None:
    # 1. Drop existing constraint
    op.drop_constraint("valid_scan_status", "scans", type_="check")
    
    # 2. Add new constraint with ai_completed
    op.create_check_constraint(
        "valid_scan_status",
        "scans",
        f"status IN ({VALID_SCAN_STATUSES})"
    )

def downgrade() -> None:
    # Revert to old status list
    OLD_STATUSES = (
        "'uploaded','validated','queued','preprocessing',"
        "'aligned','grading','reviewed','completed','failed'"
    )
    op.drop_constraint("valid_scan_status", "scans", type_="check")
    op.create_check_constraint(
        "valid_scan_status",
        "scans",
        f"status IN ({OLD_STATUSES})"
    )
