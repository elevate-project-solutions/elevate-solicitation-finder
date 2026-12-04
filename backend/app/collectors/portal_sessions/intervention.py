"""Manual intervention states for procurement portal access"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class InterventionReason(StrEnum):
    CAPTCHA_REQUIRED = "captcha_required"
    MFA_REQUIRED = "mfa_required"
    ACCESS_BLOCKED = "access_blocked"
    BOT_PROTECTION = "bot_protection"
    LOGIN_REQUIRED = "login_required"
    REGISTRATION_REQUIRED = "registration_required"

class InterventionStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"

ACCESS_INTERVENTION_REASONS = {
    "captcha_required": InterventionReason.CAPTCHA_REQUIRED,
    "mfa_required": InterventionReason.MFA_REQUIRED,
    "restricted": InterventionReason.ACCESS_BLOCKED,
    "access_blocked": InterventionReason.ACCESS_BLOCKED,
    "bot_protection": InterventionReason.BOT_PROTECTION,
    "login_required": InterventionReason.LOGIN_REQUIRED,
    "registration_required": (
        InterventionReason.REGISTRATION_REQUIRED
    ),
}

def get_intervention_reason(
        access_status: str,
) -> InterventionReason | None:
    """Maps access classifications to intervention reasons"""

    return ACCESS_INTERVENTION_REASONS.get(access_status)

@dataclass(frozen=True)
class ManualIntervention:
    """Non secret metadata describing a portal access barrier"""

    id: int
    provider: str
    portal_hostname: str
    reason: InterventionReason
    status: InterventionStatus
    created_at: datetime
    updated_at: datetime

    session_id: int | None = None
    resolved_by_user_id: int | None = None
    resolved_at: datetime | None = None

class ManualInterventionRequired(Exception):
    """Automated access is paused pending human intervention"""
    