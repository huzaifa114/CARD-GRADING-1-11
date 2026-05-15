"""Phase 1 Hardening — Add preview and thumbnail URIs.

Revision ID: 0003_add_preview_thumbnail_uris
Revises: 0002_phase5_ai_schema
Create Date: 2026-05-09 10:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_add_preview_thumbnail_uris"
down_revision: Union[str, None] = "0002_phase5_ai_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add columns
    op.add_column("scans", sa.Column("preview_s3_uri", sa.Text(), nullable=True))
    op.add_column("scans", sa.Column("thumbnail_s3_uri", sa.Text(), nullable=True))
    
    # 2. Update RLS policies (if any depend on columns, but URIs are usually just data)
    # The existing policies cover the whole 'scans' table based on org_id.


def downgrade() -> None:
    op.drop_column("scans", "thumbnail_s3_uri")
    op.drop_column("scans", "preview_s3_uri")
