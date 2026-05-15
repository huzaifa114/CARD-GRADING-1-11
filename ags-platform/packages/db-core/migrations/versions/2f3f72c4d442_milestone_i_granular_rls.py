"""milestone_i_granular_rls

Revision ID: 2f3f72c4d442
Revises: e10e5c3af0a1
Create Date: 2026-05-13 10:41:27.439427

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2f3f72c4d442'
down_revision: Union[str, None] = 'e10e5c3af0a1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Drop existing basic policies ─────────────────────
    tables = ["dealers", "clients", "scans", "submissions", "cards", "users", "reports", "audit_logs"]
    
    # ── Define Granular Policy Helper ────────────────────
    def create_granular_policy(table_name):
        # 1. ORG Isolation (Always required)
        condition = "org_id = current_setting('app.current_org_id', true)::uuid"
        
        # 2. DEALER Isolation (Optional check)
        if table_name not in ["organizations", "dealers"]:
            condition += (
                " AND (current_setting('app.current_dealer_id', true) IS NULL "
                "      OR current_setting('app.current_dealer_id', true) = '' "
                "      OR dealer_id = current_setting('app.current_dealer_id', true)::uuid)"
            )
            
        # 3. CLIENT Isolation (Optional check)
        if table_name not in ["organizations", "dealers", "clients"]:
            condition += (
                " AND (current_setting('app.current_client_id', true) IS NULL "
                "      OR current_setting('app.current_client_id', true) = '' "
                "      OR client_id = current_setting('app.current_client_id', true)::uuid)"
            )

        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table_name}")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table_name} "
            f"USING (current_setting('app.current_org_id', true) IS NOT NULL AND ({condition}))"
        )
        
        # Super Admin Bypass
        op.execute(f"DROP POLICY IF EXISTS super_admin_bypass ON {table_name}")
        op.execute(
            f"CREATE POLICY super_admin_bypass ON {table_name} "
            f"USING (current_user = 'ags_internal_svc')"
        )

    # ── Apply to all tables ──────────────────────────────
    for t in tables:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        create_granular_policy(t)


def downgrade() -> None:
    tables = ["dealers", "clients", "scans", "submissions", "cards", "users", "reports", "audit_logs"]
    for t in tables:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.execute(f"DROP POLICY IF EXISTS super_admin_bypass ON {t}")
        # Note: We don't disable RLS entirely as other migrations might expect it
        # But we revert to the basic org-only policy if needed?
        # Actually, let's just restore the basic one for safety.
        op.execute(
            f"CREATE POLICY tenant_isolation ON {t} "
            f"USING ("
            f"  current_setting('app.current_org_id', true) IS NOT NULL "
            f"  AND org_id = current_setting('app.current_org_id', true)::uuid"
            f")"
        )
