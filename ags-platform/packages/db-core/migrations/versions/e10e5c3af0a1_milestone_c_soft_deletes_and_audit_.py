"""milestone_c_soft_deletes_and_audit_hardening

Revision ID: e10e5c3af0a1
Revises: c666f6e0f40c
Create Date: 2026-05-13 10:20:57.512723

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'e10e5c3af0a1'
down_revision: Union[str, None] = 'c666f6e0f40c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Soft Deletes ─────────────────────────────────────
    # submissions and reports were missing deleted_at
    tables_to_soft_delete = [
        "submissions",
        "reports",
    ]
    for table in tables_to_soft_delete:
        op.add_column(table, sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
        op.create_index(f"ix_{table}_deleted_at", table, ["deleted_at"])

    # ── Audit Log Hardening ──────────────────────────────
    # 1. Update actor_id to be a Foreign Key to users.id
    op.create_foreign_key(
        "audit_logs_actor_id_fkey",
        "audit_logs",
        "users",
        ["actor_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # 2. Add metadata_json
    op.add_column("audit_logs", sa.Column("metadata_json", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    # ── Audit Log ────────────────────────────────────────
    op.drop_column("audit_logs", "metadata_json")
    op.drop_constraint("audit_logs_actor_id_fkey", "audit_logs", type_="foreignkey")

    # ── Soft Deletes ─────────────────────────────────────
    tables_to_soft_delete = [
        "organizations",
        "dealers",
        "clients",
        "users",
        "cards",
        "submissions",
        "reports",
    ]
    for table in tables_to_soft_delete:
        op.drop_index(f"ix_{table}_deleted_at", table_name=table)
        op.drop_column(table, "deleted_at")
