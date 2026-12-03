from unittest.mock import MagicMock

import pytest

from app.collectors.portal_sessions.authentication import (
    capture_verified_state,
    validate_storage_state,
)
from app.collectors.portal_sessions.browser import (
    create_session_context,
)
from app.collectors.portal_sessions.models import (
    SessionAuthorizationError,
)


@pytest.fixture
def state():
    return {
        "cookies": [
            {
                "name": "test_session",
                "value": "fake-test-value",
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


def test_valid_state(state):
    validate_storage_state(
        state,
        "portal.example.com",
    )


@pytest.mark.parametrize(
    "domain",
    [
        "other.example.com",
        ".example.com",
        "portal.example.com.evil.com",
    ],
)
def test_out_of_scope_cookie(state, domain):
    state["cookies"][0]["domain"] = domain

    with pytest.raises(SessionAuthorizationError):
        validate_storage_state(
            state,
            "portal.example.com",
        )


def test_insecure_cookie_rejected(state):
    state["cookies"][0]["secure"] = False

    with pytest.raises(SessionAuthorizationError):
        validate_storage_state(
            state,
            "portal.example.com",
        )


@pytest.mark.parametrize(
    "origin",
    [
        "http://portal.example.com",
        "https://other.example.com",
        "https://portal.example.com:8080",
    ],
)
def test_out_of_scope_origin(state, origin):
    state["origins"] = [
        {
            "origin": origin,
            "localStorage": [],
        }
    ]

    with pytest.raises(SessionAuthorizationError):
        validate_storage_state(
            state,
            "portal.example.com",
        )


def test_verified_capture(state):
    context = MagicMock()
    context.storage_state.return_value = state

    result = capture_verified_state(
        context,
        "portal.example.com",
        verify_identity=lambda: True,
    )

    assert result == state


def test_unverified_capture_rejected():
    context = MagicMock()

    with pytest.raises(SessionAuthorizationError):
        capture_verified_state(
            context,
            "portal.example.com",
            verify_identity=lambda: False,
        )

    context.storage_state.assert_not_called()


def test_empty_state_rejected():
    context = MagicMock()

    context.storage_state.return_value = {
        "cookies": [],
        "origins": [],
    }

    with pytest.raises(SessionAuthorizationError):
        capture_verified_state(
            context,
            "portal.example.com",
            verify_identity=lambda: True,
        )


def test_browser_context_restoration(state):
    browser = MagicMock()

    create_session_context(
        browser,
        state,
        "portal.example.com",
    )

    browser.new_context.assert_called_once_with(
        storage_state=state,
        accept_downloads=False,
        ignore_https_errors=False,
        service_workers="block",
    )
