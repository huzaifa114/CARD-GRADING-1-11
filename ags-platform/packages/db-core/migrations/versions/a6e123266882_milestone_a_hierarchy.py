"""milestone_a_hierarchy

Revision ID: a6e123266882
Revises: 0005_ai_completed_status
Create Date: 2026-05-13 09:23:18.197914

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'a6e123266882'
down_revision: Union[str, None] = '0005_ai_completed_status'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── dealers ──────────────────────────────────────────
    op.create_table(
        "dealers",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("code", sa.String(50), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("contact_email", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_dealers_org_id", "dealers", ["org_id"])
    op.create_unique_constraint("uq_dealers_code", "dealers", ["code"])

    # ── clients ──────────────────────────────────────────
    op.create_table(
        "clients",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dealer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("dealers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("phone", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_clients_org_id", "clients", ["org_id"])
    op.create_index("ix_clients_dealer_id", "clients", ["dealer_id"])

    # ── Add columns to existing tables ────────────────────
    for table_name in ["users", "cards", "submissions", "scans"]:
        op.add_column(table_name, sa.Column("dealer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("dealers.id", ondelete="SET NULL"), nullable=True))
        op.add_column(table_name, sa.Column("client_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("clients.id", ondelete="SET NULL"), nullable=True))
        op.create_index(f"ix_{table_name}_dealer_id", table_name, ["dealer_id"])
        op.create_index(f"ix_{table_name}_client_id", table_name, ["client_id"])

    # ── Enable RLS ────────────────────────────────────────
    for table in ["dealers", "clients"]:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ("
            f"  current_setting('app.current_org_id', true) IS NOT NULL "
            f"  AND org_id = current_setting('app.current_org_id', true)::uuid"
            f")"
        )
        op.execute(
            f"CREATE POLICY super_admin_bypass ON {table} "
            f"USING (current_user = 'ags_internal_svc')"
        )


def downgrade() -> None:
    # ── Remove RLS ────────────────────────────────────────
    for table in ["dealers", "clients"]:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"DROP POLICY IF EXISTS super_admin_bypass ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    # ── Remove columns ────────────────────────────────────
    for table_name in ["scans", "submissions", "cards", "users"]:
        op.drop_index(f"ix_{table_name}_client_id", table_name)
        op.drop_index(f"ix_{table_name}_dealer_id", table_name)
        op.drop_column(table_name, "client_id")
        op.drop_column(table_name, "dealer_id")

    op.drop_table("clients")
    op.drop_table("dealers")
