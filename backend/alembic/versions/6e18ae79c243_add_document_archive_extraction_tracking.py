"""add document archive extraction tracking

Revision ID: 6e18ae79c243
Revises: 4a5145ab0bb5
Create Date: 2026-12-16 14:43:43.633825

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6e18ae79c243'
down_revision: Union[str, Sequence[str], None] = '4a5145ab0bb5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE document_archive_extractions (
            parent_version_id BIGINT PRIMARY KEY
                REFERENCES document_versions(id)
                ON DELETE CASCADE,
            
            status TEXT NOT NULL,
        
            attempt_count INTEGER NOT NULL DEFAULT 0,
        
            checked_at TIMESTAMPTZ NOT NULL
                DEFAULT NOW(),
            
            next_retry_at TIMESTAMPTZ,
        
            error_message TEXT,
        
            CONSTRAINT archive_extraction_status_check
                CHECK(
                    status IN (
                        'extracted',
                        'partial',
                        'rejected',
                        'failed'
                    )
                ),
            
            CONSTRAINT archive_attempt_count_check
                CHECK (attempt_count >= 0)
        )
    """)

    op.execute("""
        CREATE TABLE document_archive_members (
            parent_version_id BIGINT NOT NULL
                REFERENCES document_archive_extractions(
                    parent_version_id
                )
                ON DELETE CASCADE,
                
            member_path TEXT NOT NULL,
            
            member_status TEXT NOT NULL,
            
            uncompressed_size BIGINT NOT NULL,
            
            child_version_id BIGINT UNIQUE
                REFERENCES document_versions(id)
                DEFERRABLE INITIALLY DEFERRED,
                
            error_message TEXT,
            
            created_at TIMESTAMPTZ NOT NULL
                DEFAULT NOW(),
                
            PRIMARY KEY (
                parent_version_id,
                member_path
            ),
            
            CONSTRAINT archive_member_status_check
                CHECK (
                    member_status IN (
                        'stored',
                        'unsupported',
                        'invalid',
                        'nested_archive'
                    )
                ),
            
            CONSTRAINT archive_member_size_check
                CHECK (uncompressed_size >= 0),
                
            CONSTRAINT archive_member_child_check
                CHECK (
                    (
                        member_status = 'stored'
                        AND child_version_id IS NOT NULL
                    )
                    OR (
                        member_status <> 'stored'
                        AND child_version_id IS NULL
                    )
                )
        )
    """)

    op.execute("""
        CREATE INDEX idx_archive_extractions_retry
        ON document_archive_extractions (
            status,
            next_retry_at
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE document_archive_members")
    op.execute("DROP TABLE document_archive_extractions")