import pytest

from app.collectors.portal_sessions.intervention import (
    InterventionReason,
    get_intervention_reason,
)


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (
            "captcha_required",
            InterventionReason.CAPTCHA_REQUIRED,
        ),
        (
            "mfa_required",
            InterventionReason.MFA_REQUIRED,
        ),
        (
            "restricted",
            InterventionReason.ACCESS_BLOCKED,
        ),
        (
            "access_blocked",
            InterventionReason.ACCESS_BLOCKED,
        ),
        (
            "bot_protection",
            InterventionReason.BOT_PROTECTION,
        ),
        (
            "login_required",
            InterventionReason.LOGIN_REQUIRED,
        ),
        (
            "registration_required",
            InterventionReason.REGISTRATION_REQUIRED,
        ),
    ],
)
def test_intervention_mapping(status, reason):
    assert get_intervention_reason(status) == reason

@pytest.mark.parametrize(
    "status",
    [
        "reachable",
        "unknown",
        "unavailable",
        "http_error",
        "check_failed",
        "redirect_loop",
        "unresolved",
    ],
)
def test_non_intervention_status(status):
    assert get_intervention_reason(status) is None