"""milestone_d_grading_immutability

Revision ID: c666f6e0f40c
Revises: a228874eac84
Create Date: 2026-05-13 09:35:26.528739

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'c666f6e0f40c'
down_revision: Union[str, None] = 'a228874eac84'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Modify grading_results ───────────────────────────
    # 1. Add new columns
    op.add_column("grading_results", sa.Column("version", sa.Integer(), server_default="1", nullable=False))
    op.add_column("grading_results", sa.Column("is_locked", sa.Boolean(), server_default="true", nullable=False))
    op.add_column("grading_results", sa.Column("manual_override", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("grading_results", sa.Column("original_result_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("grading_results.id", ondelete="SET NULL"), nullable=True))

    # 2. Remove old unique constraint on scan_id
    op.drop_constraint("grading_results_scan_id_key", "grading_results", type_="unique")

    # 3. Add new unique constraint
    op.create_unique_constraint("uq_grading_results_scan_version", "grading_results", ["scan_id", "version"])

    # 4. Add index on version
    op.create_index("ix_grading_results_version", "grading_results", ["version"])


def downgrade() -> None:
    # 1. Remove new indexes and constraints
    op.drop_index("ix_grading_results_version", "grading_results")
    op.drop_constraint("uq_grading_results_scan_version", "grading_results", type_="unique")

    # 2. Restore old unique constraint
    op.create_unique_constraint("grading_results_scan_id_key", "grading_results", ["scan_id"])

    # 3. Remove columns
    op.drop_column("grading_results", "original_result_id")
    op.drop_column("grading_results", "manual_override")
    op.drop_column("grading_results", "is_locked")
    op.drop_column("grading_results", "version")
