"""create document review tasks

Revision ID: 3a16c228c87f
Revises: f9a9e5efc366
Create Date: 2026-12-30 12:54:20.157282

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3a16c228c87f'
down_revision: Union[str, Sequence[str], None] = 'f9a9e5efc366'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE document_review_tasks (
            id BIGINT GENERATED ALWAYS AS IDENTITY
                PRIMARY KEY,
                
            solicitation_id BIGINT NOT NULL
                REFERENCES solicitations(id)
                ON DELETE CASCADE,
                
            document_id BIGINT
                REFERENCES solicitation_documents(id)
                ON DELETE CASCADE,
                
            document_version_id BIGINT
                REFERENCES document_versions(id)
                ON DELETE SET NULL,
                
            external_link_id BIGINT
                REFERENCES solicitation_external_links(id)
                ON DELETE CASCADE,
                
            issue_key TEXT NOT NULL UNIQUE,
            
            issue_type TEXT NOT NULL CHECK (
                issue_type IN (
                        'no_documents_discovered',
                        'discovery_failed',
                        'download_blocked',
                        'download_failed',
                        'unsupported_document',
                        'portal_access_required',
                        'archive_incomplete',
                        'addendum_refresh_failed'
                    )
                ),
                
                evidence TEXT NOT NULL,
                
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (
                        status IN (
                            'open',
                            'in_review',
                            'resolved',
                            'dismissed'
                        )
                    ),
                    
                is_current BOOLEAN NOT NULL DEFAULT TRUE,
                
                assigned_user_id BIGINT
                    REFERENCES app_users(id)
                    ON DELETE SET NULL,
                    
                first_detected_at TIMESTAMPTZ NOT NULL
                    DEFAULT NOW(),
                    
                last_detected_at TIMESTAMPTZ NOT NULL
                    DEFAULT NOW(),
                    
                updated_at TIMESTAMPTZ NOT NULL
                    DEFAULT NOW(),
                    
                closed_at TIMESTAMPTZ,
                
                closed_by_user_id BIGINT
                    REFERENCES app_users(id)
                    ON DELETE SET NULL,
                    
                resolution_note TEXT,
                
                CONSTRAINT document_review_closure_check
                    CHECK (
                        (
                            status IN ('resolved', 'dismissed')
                            AND closed_at IS NOT NULL
                            AND resolution_note IS NOT NULL
                            AND LENGTH(TRIM(resolution_note)) > 0
                        )
                        OR (
                            status IN ('open', 'in_review')
                            AND closed_at IS NULL
                            AND closed_by_user_id IS NULL
                            AND resolution_note IS NULL
                        )
                    )
        )
    """)

    op.execute("""
        CREATE INDEX idx_document_review_solicitation
        ON document_review_tasks (solicitation_id)
    """)

    op.execute("""
        CREATE INDEX idx_document_review_queue
        ON document_review_tasks (
            status,
            is_current,
            first_detected_at
        )
    """)

    op.execute("""
        CREATE INDEX idx_document_review_assigned_user
        ON document_review_tasks (assigned_user_id)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE document_review_tasks")
