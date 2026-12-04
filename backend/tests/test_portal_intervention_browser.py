"""Tests for browser-based manual interventions"""

from unittest.mock import Mock, patch

import pytest

from app.collectors.portal_adapters.bonfire import (
    BonfireAdapter,
    detect_access_restriction,
)
from app.collectors.portal_adapters.browser import (
    restrict_bonfire_requests,
)
from app.collectors.portal_adapters.registry import (
    get_adapter,
)
from app.collectors.portal_sessions.intervention import (
    ManualInterventionRequired,
)

PORTAL_URL = "https://agency.bonfirehub.com/portal/"

@pytest.mark.parametrize(
    ("body", "status", "expected"),
    [
        (
            "Please complete the CAPTCHA",
            200,
            "captcha_required",
        ),
        (
            "Enter your verification code",
            200,
            "mfa_required",
        ),
        (
            "Checking your browser",
            403,
            "bot_protection",
        ),
        (
            "Access denied",
            403,
            "restricted",
        ),
        (
            "Verify you are human. Please complete the CAPTCHA",
            403,
            "captcha_required",
        ),
    ],
)
def test_browser_access_detection(body, status, expected):
    result = detect_access_restriction(
        url=PORTAL_URL,
        title="Portal",
        body_text=body,
        http_status=status,
    )

    assert result is not None
    assert result[0] == expected

def test_informational_mfa_text():
    result = detect_access_restriction(
        url=PORTAL_URL,
        title="Public opportunities",
        body_text="We support multi-factor authentication.",
        http_status=200
    )

    assert result is None

def test_registry_injects_manager():
    manager = Mock()

    adapter = get_adapter(
        "euna_bonfire",
        intervention_manager=manager,
    )

    assert isinstance(adapter, BonfireAdapter)
    assert adapter.intervention_manager is manager

def test_registry_without_manager():
    adapter = get_adapter("euna_bonfire")

    assert isinstance(adapter, BonfireAdapter)
    assert adapter.intervention_manager is None

def test_blocked_portal_does_not_launch_browser():
    manager = Mock()

    manager.require_access_allowed.side_effect = (
        ManualInterventionRequired("Portal blocked")
    )

    adapter = BonfireAdapter(
        intervention_manager=manager,
    )

    with(
        patch(
            "app.collectors.portal_adapters.bonfire."
            "validate_public_url"
        ),
        patch(
            "app.collectors.portal_adapters.bonfire."
            "browser_page"
        ) as browser,
    ):
        with pytest.raises(ManualInterventionRequired):
            adapter.inspect(PORTAL_URL)

        browser.assert_not_called()

def test_blocked_browser_request():
    manager = Mock()

    manager.require_access_allowed.side_effect = (
        ManualInterventionRequired("Portal blocked")
    )

    route = Mock()
    route.request.url = PORTAL_URL

    with patch(
        "app.collectors.portal_adapters.browser."
        "validate_public_url"
    ):
        restrict_bonfire_requests(
            route,
            intervention_manager=manager,
        )

    route.abort.assert_called_once()
    route.continue_.assert_not_called()

def test_allowed_browser_request():
    manager = Mock()

    route = Mock()
    route.request.url = PORTAL_URL

    with patch(
        "app.collectors.portal_adapters.browser."
        "validate_public_url"
    ):
        restrict_bonfire_requests(
            route,
            intervention_manager=manager,
        )

    manager.require_access_allowed.assert_called_once_with(
        provider="euna_bonfire",
        portal_hostname="agency.bonfirehub.com",
    )

    route.continue_.assert_called_once()
    route.abort.assert_not_called()

def test_unsupported_domain_remains_blocked():
    manager = Mock()

    route = Mock()
    route.request.url = "https://example.com"

    restrict_bonfire_requests(
        route,
        intervention_manager=manager,
    )

    route.abort.assert_called_once()
    route.continue_.assert_not_called()
    manager.require_access_allowed.assert_not_called()

def test_access_barrier_is_recorded():
    manager = Mock()

    adapter = BonfireAdapter(
        intervention_manager=manager,
    )

    adapter._record_access_result(
        PORTAL_URL,
        "captcha_required",
    )

    manager.record_access_result.assert_called_once_with(
        provider="euna_bonfire",
        portal_hostname="agency.bonfirehub.com",
        access_status="captcha_required",
    )

def test_database_failure_aborts_requests():
    manager = Mock()

    manager.require_access_allowed.side_effect = (
        RuntimeError("Database unavailable")
    )

    route = Mock()
    route.request.url= PORTAL_URL

    with patch(
        "app.collectors.portal_adapters.browser."
        "validate_public_url"
    ):
        with pytest.raises(RuntimeError):
            restrict_bonfire_requests(
                route,
                intervention_manager=manager,
            )

    route.abort.assert_called_once()
    route.continue_.assert_not_called()