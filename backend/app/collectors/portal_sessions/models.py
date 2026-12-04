"""Models for authorized procurement portal sessions"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from app.collectors.portal_sessions.intervention import (
    InterventionReason,
    get_intervention_reason,
)


class SessionStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    EXPIRED = "expired"
    INVALID = "invalid"
    REVOKED = "revoked"


class PortalSessionError(Exception):
    """Base exception for portal session operations"""


class SessionAuthorizationError(PortalSessionError):
    """The requested session use is not authorized"""


class SessionEncryptionError(PortalSessionError):
    """Session encryption or decryption failed"""


class SessionStorageError(PortalSessionError):
    """Secure session storage failed"""


class SessionUnavailableError(PortalSessionError):
    """The request session cannot be reused"""


@dataclass(frozen=True)
class PortalSession:
    """Non secret metadata describing a portal session"""

    id: int
    owner_user_id: int
    provider: str
    portal_hostname: str
    account_label: str
    storage_key: UUID
    key_version: int
    status: SessionStatus
    automation_authorized: bool
    authorization_reference: str | None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime

    last_validated_at: datetime | None = None
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None

    @property
    def intervention_reason(self) -> InterventionReason | None:
        return get_intervention_reason(self.access_status)

    @property
    def requires_manual_intervention(self) -> bool:
        return self.intervention_reason is not None