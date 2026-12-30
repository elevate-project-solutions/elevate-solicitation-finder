"""add addendum monitoring checks

Revision ID: f9a9e5efc366
Revises: a0e4d3d8caca
Create Date: 2026-12-30 12:19:35.449298

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f9a9e5efc366'
down_revision: Union[str, Sequence[str], None] = 'a0e4d3d8caca'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE solicitation_addendum_checks (
            solicitation_id BIGINT PRIMARY KEY
                REFERENCES solicitations(id) ON DELETE CASCADE,
            last_checked_at TIMESTAMPTZ NOT NULL,
            last_success_at TIMESTAMPTZ,
            next_check_at TIMESTAMPTZ,
            status TEXT NOT NULL CHECK (
                status IN ('success', 'failed', 'blocked')
            ),
            failure_count INTEGER NOT NULL DEFAULT 0
                CHECK (failure_count >= 0),
            error_message TEXT
        )
    """)
    op.execute("""
        CREATE INDEX idx_solicitation_addendum_checks_due
        ON solicitation_addendum_checks (next_check_at)
    """)
    op.execute("""
        CREATE TABLE addendum_document_checks (
            document_id BIGINT PRIMARY KEY
                REFERENCES solicitation_documents(id) ON DELETE CASCADE,
            last_checked_version_id BIGINT
                REFERENCES document_versions(id) ON DELETE SET NULL,
            last_checked_at TIMESTAMPTZ NOT NULL,
            last_success_at TIMESTAMPTZ,
            next_check_at TIMESTAMPTZ,
            status TEXT NOT NULL CHECK (
                status IN ('unchanged', 'changed', 'failed', 'blocked',
                           'unsupported')
            ),
            failure_count INTEGER NOT NULL DEFAULT 0
                CHECK (failure_count >= 0),
            error_message TEXT
        )
    """)
    op.execute("""
        CREATE INDEX idx_addendum_document_checks_due
        ON addendum_document_checks (next_check_at)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE addendum_document_checks")
    op.execute("DROP TABLE solicitation_addendum_checks")
