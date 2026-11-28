"""create solicitation portal inspections

Revision ID: 98e8ed2911e5
Revises: 9e5ad45add14
Create Date: 2026-11-28 15:01:27.700330

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '98e8ed2911e5'
down_revision: Union[str, Sequence[str], None] = '9e5ad45add14'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.execute(
        """
        CREATE TABLE solicitation_portal_inspections (
            external_link_id BIGINT PRIMARY KEY
                REFERENCES solicitation_external_links(id)
                ON DELETE CASCADE,
                
            provider TEXT NOT NULL,
            destination_url TEXT,
            access_status TEXT NOT NULL,
            
            project_url TEXT,
            project_number TEXT,
            project_title TEXT,
            project_match_method TEXT,
            
            document_status TEXT NOT NULL
                DEFAULT 'not_checked',
                
            documents JSONB NOT NULL DEFAULT '[]'::jsonb,
            
            access_evidence TEXT,
            error_message TEXT,
            
            checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        
        CREATE INDEX idx_portal_inspections_status
        ON solicitation_portal_inspections(access_status);
        
        CREATE INDEX idx_portal_inspections_checked_at
        ON solicitation_portal_inspections(checked_at);
        """
    )


def downgrade():
    op.execute(
        "DROP TABLE solicitation_portal_inspections"
    )