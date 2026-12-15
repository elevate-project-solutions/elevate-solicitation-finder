"""add document acquisition tracking

Revision ID: 4a5145ab0bb5
Revises: d096bb50df7a
Create Date: 2026-12-10 16:29:42.332197

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "4a5145ab0bb5"
down_revision: Union[str, Sequence[str], None] = "d096bb50df7a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE document_versions
        ADD COLUMN download_status TEXT
            NOT NULL DEFAULT 'pending',
        ADD COLUMN download_attempt_count INTEGER
            NOT NULL DEFAULT 0,
        ADD COLUMN last_download_attempt_at TIMESTAMPTZ,
        ADD COLUMN next_download_attempt_at TIMESTAMPTZ,
        ADD COLUMN download_error TEXT,
        ADD COLUMN download_retryable BOOLEAN
            NOT NULL DEFAULT FALSE
        """
    )

    op.execute(
        """
        UPDATE document_versions
        SET download_status = 'downloaded'
        WHERE storage_key IS NOT NULL
            AND sha256_hash IS NOT NULL
            AND mime_type IS NOT NULL
            AND file_size_bytes > 0
        """
    )

    op.execute(
        """
        ALTER TABLE document_versions
        ADD CONSTRAINT
            document_versions_download_status_check
        CHECK (
            download_status IN (
                'pending',
                'downloaded',
                'failed',
                'blocked',
                'unsupported'
            )
        ),
        ADD CONSTRAINT
            document_versions_attempt_count_check
        CHECK (
            download_attempt_count >= 0
        ),
        ADD CONSTRAINT
            document_versions_download_metadata_check
        CHECK (
            download_status <> 'downloaded'
            OR (
                storage_key IS NOT NULL
                AND sha256_hash IS NOT NULL
                AND mime_type IS NOT NULL
                AND file_size_bytes IS NOT NULL
                AND file_size_bytes > 0
            )
        )
        """
    )

    op.execute(
        """
        CREATE INDEX idx_document_versions_download_queue
        ON document_versions (
            download_status,
            next_download_attempt_at,
            id
        )
        WHERE source_url IS NOT NULL
        """
    )

    op.execute(
        """
        CREATE INDEX idx_document_versions_sha256
        ON document_versions (sha256_hash)
        WHERE sha256_hash IS NOT NULL
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP INDEX idx_document_versions_sha256
        """
    )

    op.execute(
        """
        DROP INDEX idx_document_versions_download_queue
        """
    )

    op.execute(
        """
        ALTER TABLE document_versions
        DROP CONSTRAINT
            document_versions_download_metadata_check,
        DROP CONSTRAINT
            document_versions_attempt_count_check,
        DROP COLUMN download_retryable,
        DROP COLUMN download_error,
        DROP COLUMN next_download_attempt_at,
        DROP COLUMN last_download_attempt_at,
        DROP COLUMN download_attempt_count,
        DROP COLUMN download_status
        """
    )
