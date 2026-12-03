"""Validation of authorized browser authentication state."""

from collections.abc import Callable
from urllib.parse import urlparse

from app.collectors.portal_sessions.models import (
    SessionAuthorizationError,
)


def validate_storage_state(
        state: dict,
        portal_hostname: str,
) -> None:
    """Rejects authentication state oputside its approved host"""

    if not isinstance(state, dict):
        raise SessionAuthorizationError(
            "Invalid browser authentication state"
        )

    cookies = state.get("cookies")
    origins = state.get("origins")

    if (
        not isinstance(cookies, list)
        or not isinstance(origins, list)
    ):
        raise SessionAuthorizationError(
            "Invalid browser authentication state"
        )

    hostname = portal_hostname.lower()

    for cookie in cookies:
        if not isinstance(cookie, dict):
            raise SessionAuthorizationError(
                "Invalid session cookie"
            )
        
        domain = cookie.get("domain")

        if (
            not isinstance(domain, str)
            or domain.lower() != hostname
        ):
            raise SessionAuthorizationError(
                "Cookie exceeds authorized portal scope"
            )

        if cookie.get("secure") is not True:
            raise SessionAuthorizationError(
                "Insecure session cookie"
            )

    for origin in origins:
        if not isinstance(origin, dict):
            raise SessionAuthorizationError(
                "Invalid session origin"
            )

        url = origin.get("origin")

        if not isinstance(url, str):
            raise SessionAuthorizationError(
                "Invalid session origin"
            )

        try:
            parsed = urlparse(url)

            valid = (
                parsed.scheme == "https"
                and parsed.hostname == hostname
                and parsed.port in (None, 443)
                and parsed.username is None
                and parsed.password is None
                and parsed.path in ("", "/")
                and not parsed.query
                and not parsed.fragment
            )

        except ValueError:
            valid = False

        if not valid:
            raise SessionAuthorizationError(
                "Origin exceeds authorized portal scope"
            )

def capture_verified_state(
    context,
    portal_hostname: str,
    verify_identity: Callable[[], bool],
) -> dict:
    """Captures state only after positive identity verification"""

    if not verify_identity():
        raise SessionAuthorizationError(
            "Authenticated account identity was not verified"
        )

    state = context.storage_state()

    validate_storage_state(
        state,
        portal_hostname,
    )

    if not state["cookies"] and not state["origins"]:
        raise SessionAuthorizationError(
            "No reusable authentication state was captured"
        )
    
    return state