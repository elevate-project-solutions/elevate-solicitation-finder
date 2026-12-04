"""Manual intervention states for procurement portal access"""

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