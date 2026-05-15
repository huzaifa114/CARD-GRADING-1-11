"""Add metadata_status and metadata_json to Scan

Revision ID: 0004_keyence_metadata
Revises: 0003_add_preview_thumbnail_uris
Create Date: 2026-05-11 10:18:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '0004_keyence_metadata'
down_revision = '0003_add_preview_thumbnail_uris'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('scans', sa.Column('metadata_status', sa.String(length=50), nullable=True, server_default='missing'))
    op.add_column('scans', sa.Column('metadata_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True))

def downgrade():
    op.drop_column('scans', 'metadata_json')
    op.drop_column('scans', 'metadata_status')
