"""add document object copies

Revision ID: a0e4d3d8caca
Revises: 6e18ae79c243
Create Date: 2026-12-22 13:42:50.304754

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a0e4d3d8caca'
down_revision: Union[str, Sequence[str], None] = '6e18ae79c243'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE document_object_copies (
            bucket TEXT NOT NULL,
            storage_key TEXT NOT NULL,
            
            sha256_hash TEXT NOT NULL,
            file_size_bytes BIGINT NOT NULL,
            mime_type TEXT NOT NULL,
            
            status TEXT NOT NULL,
            remote_version_id TEXT,
            
            attempt_count INTEGER NOT NULL DEFAULT 1,
            
            checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            next_retry_at TIMESTAMPTZ,
            
            error_message TEXT,
            
            PRIMARY KEY (bucket, storage_key),
            
            CONSTRAINT ck_object_copy_status
                CHECK (
                    status IN ('verified', 'failed')
                ),
                
            CONSTRAINT ck_object_copy_hash
                CHECK (
                    sha256_hash ~ '^[0-9a-f]{64}$'
                ),
                
            CONSTRAINT ck_object_copy_size
                CHECK (file_size_bytes > 0),
                
            CONSTRAINT ck_object_copy_attempts
                CHECK (attempt_count > 0),
                
            CONSTRAINT ck_object_copy_verified
                CHECK (
                    status <> 'verified'
                    OR remote_version_id IS NOT NULL
                )
        )
    """)

    op.execute("""
        CREATE INDEX ix_document_object_copies_retry
        ON document_object_copies (
            status,
            next_retry_at
        )
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE document_object_copies
    """)