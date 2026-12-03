"""Lifecycle and authorization management for portal sessions"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import text

from app.collectors.portal_sessions.authentication import (
    validate_storage_state,
)
from app.collectors.portal_sessions.encryption import (
    SessionCipher,
)
from app.collectors.portal_sessions.models import (
    PortalSession,
    SessionAuthorizationError,
    SessionStatus,
    SessionUnavailableError,
)


def require_active_admin(connection, user_id: int) -> None:
    authorized = connection.execute(
        text(
            """
            SELECT EXISTS (
                SELECT 1
                FROM app_users u
                JOIN user_roles ur
                    ON ur.user_id = u.id
                JOIN roles r
                    ON r.id = ur.role_id
                WHERE u.id = :user_id
                    AND u.account_status = 'active'
                    AND r.role_name = 'admin'
            )
            """
        ),
        {"user_id": user_id},
    ).scalar_one()

    if not authorized:
        raise SessionAuthorizationError(
            "Active admin access is required"
        )

def authorize_session(
    session: PortalSession,
    user_id: int,
    provider: str,
    portal_hostname: str,
    now: datetime,
) -> None:
    if session.owner_user_id != user_id:
        raise SessionAuthorizationError(
            "Session ownership mismatch"
        )

    if session.provider != provider:
        raise SessionAuthorizationError(
            "Session provider mismatch"
        )

    if session.portal_hostname != portal_hostname.lower():
        raise SessionAuthorizationError(
            "Session hostname mismatch"
        )
    
    if not session.automation_authorized:
        raise SessionAuthorizationError(
            "Automated session use is not authorized"
        )

    if not (
        session.authorization_reference
        and session.authorization_reference.strip()
    ):
        raise SessionAuthorizationError(
            "Authorization reference is required"
        )

    if session.status != SessionStatus.ACTIVE:
        raise SessionUnavailableError(
            "Session is not active"
        )

    if session.expires_at <= now:
        raise SessionUnavailableError(
            "Session is expired"
        )

def session_binding(session: PortalSession) -> dict:
    """Metadata cryptographically bound to session state"""

    return {
        "session_id": session.id,
        "owner_user_id": session.owner_user_id,
        "provider": session.provider,
        "portal_hostname": session.portal_hostname,
        "account_label": session.account_label,
        "storage_key": str(session.storage_key),
        "key_version": session.key_version,
        "automation_authorized": session.automation_authorized,
        "expires_at": session.expires_at.astimezone(
            UTC
        ).isoformat(),
    }

def row_to_session(row) -> PortalSession:
    values = dict(row)

    values["status"] = SessionStatus(
        values["status"]
    )

    return PortalSession(**values)

class SessionManager:
    """Coordinates database metadata and encrypted session files"""

    def __init__(
        self,
        engine,
        storage,
        key_manager,
        *,
        enabled: bool = False,
        max_age_hours: int = 24,
    ):
        self.engine = engine
        self.storage = storage
        self.key_manager = key_manager
        self.enabled = enabled
        self.max_age_hours = max_age_hours

    def require_enabled(self) -> None:
        if not self.enabled:
            raise SessionAuthorizationError(
                "Authorized portal sessions are disabled"
            )

    def get_session(
        self,
        connection,
        session_id: int,
    ) -> PortalSession:
        row = connection.execute(
            text(
                """
                SELECT *
                FROM portal_sessions
                WHERE id = :session_id
                FOR UPDATE
                """
            ),
            {"session_id": session_id},
        ).mappings().one_or_none()

        if row is None:
            raise SessionUnavailableError(
                "Portal session does not exist"
            )
        
        return row_to_session(row)

    def audit (
        self,
        connection,
        user_id: int,
        session_id: int,
        action: str,
    ) -> None:
        connection.execute(
            text(
                """
                INSERT INTO audit_logs (
                    actor_user_id,
                    action,
                    entity_type,
                    entity_id
                )
                VALUES (
                    :user_id,
                    :action,
                    'portal_session',
                    :session_id
                )
                """
            ),
            {
                "user_id": user_id,
                "action": action,
                "session_id": session_id,
            },
        )

    def save_verified_session(
        self,
        *,
        user_id: int,
        provider: str,
        portal_hostname: str,
        account_label: str,
        authorization_reference: str,
        state: dict,
    ) -> int:
        self.require_enabled()

        if not authorization_reference.strip():
            raise SessionAuthorizationError(
                "Authorization reference is required"
            )

        if not 1 <= self.max_age_hours <= 168:
            raise SessionAuthorizationError(
                "Invalid session lifetime"
            )

        hostname = portal_hostname.lower()

        validate_storage_state(
            state,
            hostname,
        )

        storage_key = uuid4()
        key_version = 1

        expires_at = datetime.now(UTC) + timedelta(
            hours=self.max_age_hours
        )

        file_written = False

        try:
            with self.engine.begin() as connection:
                require_active_admin(
                    connection,
                    user_id,
                )

                row = connection.execute(
                    text(
                        """
                        INSERT INTO portal_sessions (
                            owner_user_id,
                            provider,
                            portal_hostname,
                            account_label,
                            storage_key,
                            key_version,
                            status,
                            automation_authorized,
                            authorization_reference,
                            expires_at,
                            last_validated_at
                        )
                        VALUES (
                            :user_id,
                            :provider,
                            :hostname,
                            :account_label,
                            :storage_key,
                            :key_version,
                            'active',
                            TRUE,
                            :authorization_reference,
                            :expires_at,
                            NOW()
                        )
                        RETURNING *
                        """
                    ),
                    {
                        "user_id": user_id,
                        "provider": provider,
                        "hostname": hostname,
                        "account_label": account_label,
                        "storage_key": storage_key,
                        "key_version": key_version,
                        "authorization_reference": (
                            authorization_reference
                        ),
                        "expires_at": expires_at,
                    },
                ).mappings().one()

                session = row_to_session(row)

                key = self.key_manager.get_key(
                    key_version,
                    create=True,
                )

                encrypted = SessionCipher(key).encrypt(
                    {
                        "binding": session_binding(session),
                        "storage_state": state,
                    }
                )

                self.storage.write(
                    storage_key,
                    encrypted,
                )

                file_written = True

                self.audit(
                    connection,
                    user_id,
                    session.id,
                    "portal_session_created",
                )

            return session.id

        except Exception:
            if file_written:
                self.storage.delete(storage_key)

            raise

    def load_session(
        self,
        *,
        session_id: int,
        user_id: int,
        provider: str,
        portal_hostname: str,
    ) -> dict:
        self.require_enabled()

        with self.engine.begin() as connection:
            require_active_admin(
                connection,
                user_id,
            )

            session = self.get_session(
                connection,
                session_id,
            )

            authorize_session(
                session,
                user_id,
                provider,
                portal_hostname,
                datetime.now(UTC),
            )

            key = self.key_manager.get_key(
                session.key_version
            )

            encrypted = self.storage.read(
                session.storage_key
            )

            payload = SessionCipher(key).decrypt(
                encrypted
            )

            if payload.get("binding") != session_binding(
                session
            ):
                raise SessionAuthorizationError(
                    "Session metadata integrity check failed"
                )

            state = payload.get("storage_state")

            validate_storage_state(
                state,
                session.portal_hostname,
            )

            connection.execute(
                text(
                    """
                    UPDATE portal_sessions
                    SET last_used_at = NOW(),
                        updated_at = NOW()
                    WHERE id = :session_id
                    """
                ),
                {"session_id": session_id},
            )

            self.audit(
                connection,
                user_id,
                session_id,
                "portal_session_loaded",
            )

            return state

    def revoke_session(
        self,
        *,
        session_id: int,
        user_id: int,
    ) -> None:
        with self.engine.begin() as connection:
            require_active_admin(
                connection,
                user_id,
            )

            session = self.get_session(
                connection,
                session_id,
            )

            if session.owner_user_id != user_id:
                raise SessionAuthorizationError(
                    "Session ownership mismatch"
                )

            if session.status != SessionStatus.REVOKED:
                connection.execute(
                    text(
                        """
                        UPDATE portal_sessions
                        SET status = 'revoked',
                            revoked_at = NOW(),
                            updated_at = NOW()
                        WHERE id = :session_id
                        """
                    ),
                    {"session_id": session_id},
                )

                self.audit(
                    connection,
                    user_id,
                    session_id,
                    "portal_session_revoked",
                )

        self.storage.delete(
            session.storage_key
        )

    def expire_sessions(
        self,
        *,
        user_id: int,
    ) -> int:
        with self.engine.begin() as connection:
            require_active_admin(
                connection,
                user_id,
            )

            rows = connection.execute(
                text(
                    """
                    UPDATE portal_sessions
                    SET status = 'expired',
                        updated_at = NOW()
                    WHERE owner_user_id = :user_id
                        AND status IN (
                            'active',
                            'pending'
                        )
                        AND expires_at <= NOW()
                    RETURNING id
                    """
                ),
                {"user_id": user_id},
            ).mappings().all()

            for row in rows:
                self.audit(
                    connection,
                    user_id,
                    row["id"],
                    "portal_session_expired",
                )

            return len(rows)

    def invalidate_session(
        self,
        *,
        session_id: int,
        user_id: int,
    ) -> None:
        with self.engine.begin() as connection:
            require_active_admin(
                connection,
                user_id,
            )

            session = self.get_session(
                connection,
                session_id,
            )

            if session.owner_user_id != user_id:
                raise SessionAuthorizationError(
                    "Session ownership mismatch"
                )

            if session.status != SessionStatus.ACTIVE:
                raise SessionUnavailableError(
                    "Session is not active"
                )

            connection.execute(
                text(
                    """
                    UPDATE portal_sessions
                    SET status = 'invalid',
                        updated_at = NOW()
                    WHERE id = :session_id
                    """
                ),
                {"session_id": session_id},
            )

            self.audit(
                connection,
                user_id,
                session_id,
                "portal_session_invalidated",
            )

        self.storage.delete(
            session.storage_key
        )