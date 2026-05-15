"""milestone_a_alignment_complete

Revision ID: a228874eac84
Revises: a6e123266882
Create Date: 2026-05-13 09:30:31.632473

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'a228874eac84'
down_revision: Union[str, None] = 'a6e123266882'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Add columns to existing tables ────────────────────
    target_tables = [
        "grading_results", "ai_detections", "processing_jobs",
        "review_sessions", "reports", "audit_logs",
        "inference_jobs", "datasets", "dataset_samples",
        "training_runs", "heatmap_metadata"
    ]

    for table_name in target_tables:
        op.add_column(table_name, sa.Column("dealer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("dealers.id", ondelete="SET NULL"), nullable=True))
        op.add_column(table_name, sa.Column("client_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("clients.id", ondelete="SET NULL"), nullable=True))
        op.create_index(f"ix_{table_name}_dealer_id", table_name, ["dealer_id"])
        op.create_index(f"ix_{table_name}_client_id", table_name, ["client_id"])

    # ── Fix AuditLog org_id FK ───────────────────────────
    # First clean up orphan logs that would violate the constraint
    op.execute("DELETE FROM audit_logs WHERE org_id IS NOT NULL AND org_id NOT IN (SELECT id FROM organizations)")
    op.create_foreign_key("fk_audit_logs_org_id", "audit_logs", "organizations", ["org_id"], ["id"], ondelete="SET NULL")

    # ── Enable RLS on MLOps tables ────────────────────────
    mlops_tables = ["inference_jobs", "datasets", "dataset_samples", "training_runs", "heatmap_metadata"]
    for table in mlops_tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ("
            f"  current_setting('app.current_org_id', true) IS NOT NULL "
            f"  AND org_id = current_setting('app.current_org_id', true)::uuid"
            f")"
        )
        op.execute(f"DROP POLICY IF EXISTS super_admin_bypass ON {table}")
        op.execute(
            f"CREATE POLICY super_admin_bypass ON {table} "
            f"USING (current_user = 'ags_internal_svc')"
        )


def downgrade() -> None:
    # ── Remove RLS from MLOps tables ──────────────────────
    mlops_tables = ["inference_jobs", "datasets", "dataset_samples", "training_runs", "heatmap_metadata"]
    for table in mlops_tables:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"DROP POLICY IF EXISTS super_admin_bypass ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    # ── Remove Fix AuditLog org_id FK ─────────────────────
    op.drop_constraint("fk_audit_logs_org_id", "audit_logs", type_="foreignkey")

    # ── Remove columns ────────────────────────────────────
    target_tables = [
        "heatmap_metadata", "training_runs", "dataset_samples",
        "datasets", "inference_jobs", "audit_logs", "reports",
        "review_sessions", "processing_jobs", "ai_detections", "grading_results"
    ]
    for table_name in target_tables:
        op.drop_index(f"ix_{table_name}_client_id", table_name)
        op.drop_index(f"ix_{table_name}_dealer_id", table_name)
        op.drop_column(table_name, "client_id")
        op.drop_column(table_name, "dealer_id")
