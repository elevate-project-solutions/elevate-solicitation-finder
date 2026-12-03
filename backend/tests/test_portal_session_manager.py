from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.collectors.portal_sessions.manager import (
    authorize_session,
    session_binding,
)

from app.collectors.portal_sessions.models import (
    PortalSession,
    SessionAuthorizationError,
    SessionStatus,
    SessionUnavailableError,
)

@pytest.fixture
def session ():
    now = datetime.now(UTC)

    return PortalSession(
        id=1,
        owner_user_id=4,
        provider="test_provider",
        portal_hostname="portal.example.com",
        account_label="Test account",
        storage_key=uuid4(),
        key_version=1,
        status=SessionStatus.ACTIVE,
        automation_authorized=True,
        authorization_reference="Controlled test",
        created_at=now,
        updated_at=now,
        expires_at=now + timedelta(hours=1),
    )

def authorize(session):
    authorize_session(
        session,
        user_id=4,
        provider="test_provider",
        portal_hostname="portal.example.com",
        now=datetime.now(UTC),
    )

def test_authorized_session(session):
    authorize(session)

def test_wrong_owner_rejected(session):
    modified = replace(
        session,
        owner_user_id=99,
    )

    with pytest.raises(SessionAuthorizationError):
        authorize(modified)

def test_wrong_provider_rejected(session):
    modified = replace(
        session,
        provider="other_provider",
    )

    with pytest.raises(SessionAuthorizationError):
        authorize(modified)

def test_wrong_hostname_rejected(session):
    modified = replace(
        session,
        portal_hostname="other.example.com",
    )

    with pytest.raises(SessionAuthorizationError):
        authorize(modified)

def test_unauthorized_automation_rejected(session):
    modified = replace(
        session,
        automation_authorized=False,
    )

    with pytest.raises(SessionAuthorizationError):
        authorize(modified)

def test_missing_authorization_reference(session):
    modified = replace(
        session,
        authorization_reference=None,
    )

    with pytest.raises(SessionAuthorizationError):
        authorize(modified)

def test_expired_session_rejected(session):
    modified = replace(
        session,
        expires_at=(
            datetime.now(UTC)
            - timedelta(seconds=1)
        ),
    )

    with pytest.raises(SessionUnavailableError):
        authorize(modified)

@pytest.mark.parametrize(
    "status",
    [
        SessionStatus.PENDING,
        SessionStatus.EXPIRED,
        SessionStatus.INVALID,
        SessionStatus.REVOKED,
    ],
)
def test_inactive_session_rejected(session, status):
    modified = replace(
        session,
        status=status,
    )

    with pytest.raises(SessionUnavailableError):
        authorize(modified)

def test_binding_changes_with_owner(session):
    modified = replace(
        session,
        owner_user_id=99,
    )

    assert session_binding(
        session
    ) != session_binding(modified)