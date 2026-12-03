"""Models for authorized procurement portal sessions"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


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
