"""Browser context creation for verified session state"""

from app.collectors.portal_sessions.authentication import (
    validate_storage_state,
)


def create_session_context(
    browser,
    storage_state: dict,
    portal_hostname: str,
):
    """Restores authentication state without a plaintext file."""

    validate_storage_state(
        storage_state,
        portal_hostname,
    )

    context = browser.new_context(
        storage_state=storage_state,
        accept_downloads=False,
        ignore_https_errors=False,
        service_workers="block",
    )

    return context
