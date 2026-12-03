from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text

from app.collectors.portal_sessions.manager import (
    SessionManager,
)
from app.collectors.portal_sessions.models import (
    SessionUnavailableError,
)
from app.collectors.portal_sessions.storage import (
    SessionFileStorage,
)
from app.db.session import engine


class TestKeyManager:
    __test__ = False

    def __init__(self):
        self.key = Fernet.generate_key()

    def get_key(
        self,
        verstion=1,
        *,
        create=False,
    ):
        return self.key

@pytest.mark.integration
def test_session_lifecycle(tmp_path):
    account_label = f"integration-{uuid4()}"

    storage = SessionFileStorage(
        tmp_path / "sessions"
    )

    manager = SessionManager(
        engine=engine,
        storage=storage,
        key_manager=TestKeyManager(),
        enabled=True,
        max_age_hours=1,
    )

    state = {
        "cookies": [
            {
                "name": "test_session",
                "value": "synthetic-test-token",
                "domain": "portal.example.com",
                "path": "/",
                "secure": True,
                "httpOnly": True,
                "sameSite": "Lax",
                "expires": -1,
            }
        ],
        "origins": [],
    }

    session_id = None
    user_id = None

    try:
        with engine.begin() as connection:
            user_id = connection.execute(
                text(
                    """
                    INSERT INTO app_users (
                        email,
                        full_name,
                        account_status
                    )
                    VALUES (
                        :email,
                        'Integration Test User',
                        'active'
                    )
                    RETURNING id
                    """
                ),
                {
                    "email": (
                        f"{account_label}@example.invalid"
                    )
                },
            ).scalar_one()

            connection.execute(
                text(
                    """
                    INSERT INTO user_roles (
                        user_id,
                        role_id
                    )
                    SELECT :user_id, id
                    FROM roles
                    WHERE role_name = 'admin'
                    """
                ),
                {"user_id": user_id},
            )

        session_id = manager.save_verified_session(
            user_id=user_id,
            provider="test_provider",
            portal_hostname="portal.example.com",
            account_label=account_label,
            authorization_reference=(
                "Synthetic integration test"
            ),
            state=state,
        )

        restored = manager.load_session(
            session_id=session_id,
            user_id=user_id,
            provider="test_provider",
            portal_hostname="portal.example.com",
        )

        assert restored == state

        manager.revoke_session(
            session_id=session_id,
            user_id=user_id,
        )

        with pytest.raises(SessionUnavailableError):
            manager.load_session(
                session_id=session_id,
                user_id=user_id,
                provider="test_provider",
                portal_hostname="portal.example.com",
            )

        assert not list(
            storage.root.glob("*.session.enc")
        )

        with engine.connect() as connection:
            actions = connection.execute(
                text(
                    """
                    SELECT action
                    FROM audit_logs
                    WHERE entity_type = 'portal_session'
                        AND entity_id = :session_id
                    ORDER BY id
                    """
                ),
                {"session_id": session_id},
            ).scalars().all()

        assert actions == [
            "portal_session_created",
            "portal_session_loaded",
            "portal_session_revoked",
        ]

    finally:
        with engine.begin() as connection:
            if user_id is not None:
                connection.execute(
                    text(
                        """
                        DELETE FROM audit_logs
                        WHERE actor_user_id = :user_id
                            AND entity_type = 'portal_session'
                        """
                    ),
                    {"user_id": user_id},
                )

                connection.execute(
                    text(
                        """
                        DELETE FROM portal_sessions
                        WHERE owner_user_id = :user_id
                            AND provider = 'test_provider'
                        """
                    ),
                    {"user_id": user_id},
                )

                connection.execute(
                    text(
                        """
                        DELETE FROM app_users
                        WHERE id = :user_id
                        """
                    ),
                    {"user_id": user_id},
                )