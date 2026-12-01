"""created authorized portal sessions

Revision ID: 762b76eb0ff3
Revises: 98e8ed2911e5
Create Date: 2026-12-01 11:52:52.025593

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '762b76eb0ff3'
down_revision: Union[str, Sequence[str], None] = '98e8ed2911e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.execute(
        """
        CREATE TABLE portal_sessions (
            id BIGINT GENERATED ALWAYS AS IDENTITY
                PRIMARY KEY,
                
            owner_user_id BIGINT NOT NULL
                REFERENCES app_users(id)
                ON DELETE RESTRICT,
                
            provider TEXT NOT NULL,
            portal_hostname TEXT NOT NULL,
            account_label TEXT NOT NULL,
            
            storage_key UUID NOT NULL UNIQUE,
            key_version INTEGER NOT NULL DEFAULT 1,
            
            status TEXT NOT NULL DEFAULT 'pending',
            
            automation_authorized BOOLEAN NOT NULL
                DEFAULT FALSE,
                
            authorization_reference TEXT,
            
            created_at TIMESTAMPTZ NOT NULL
                DEFAULT NOW(),
                
            updated_at TIMESTAMPTZ NOT NULL
                DEFAULT NOW(),
                
            expires_at TIMESTAMPTz NOT NULL,
            
            last_validated_at TIMESTAMPTZ,
            last_used_at TIMESTAMPTZ,
            revoked_at TIMESTAMPTZ,
            
            CONSTRAINT portal_session_status_check
                CHECK (
                    status IN (
                        'pending',
                        'active',
                        'expired',
                        'invalid',
                        'revoked'
                    )
                ),
                
            CONSTRAINT portal_session_key_version_check
                CHECK(key_version > 0),
                
            CONSTRAINT portal_session_expiration_check
                CHECK (expires_at > created_at),
                
            CONSTRAINT portal_session_authorization_check
                CHECK (
                    NOT automation_authorized
                    OR (
                        authorization_reference IS NOT NULL
                        AND LENGTH(
                            TRIM(authorization_reference)
                        ) > 0
                    )
                ),
                
            CONSTRAINT portal_session_revocation_check
                CHECK (
                    (status = 'revoked')
                    = (revoked_at IS NOT NULL)
                ),
            
            CONSTRAINT portal_session_metadata_check
                CHECK (
                    LENGTH(TRIM(provider)) > 0
                    AND LENGTH(TRIM(portal_hostname)) > 0
                    AND LENGTH(TRIM(account_label)) > 0
                )
        );
        
        CREATE INDEX idx_portal_sessions_owner
            ON portal_sessions(owner_user_id);
            
        CREATE INDEX idx_portal_sessions_provider_host
            ON portal_sessions(provider, portal_hostname);
            
        CREATE INDEX idx_portal_sessions_expiration
            ON portal_sessions(status, expires_at);
            
        CREATE UNIQUE INDEX idx_portal_sessions_active_account
            ON portal_sessions(
                owner_user_id,
                provider,
                portal_hostname,
                account_label
            )
            WHERE status IN ('pending', 'active');
        """
    )


def downgrade():
    op.execute("DROP TABLE portal_sessions")
