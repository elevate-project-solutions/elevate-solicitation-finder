"""Manages browser resources for procurement inspection"""

from contextlib import contextmanager
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from app.collectors.external_portal_checker import (
    validate_public_url,
)
from app.collectors.portal_sessions.intervention import (
    ManualInterventionRequired,
)

BONFIRE_DOMAINS = (
    "bonfire.com",
    "gobonfire.com",
    "bonfirehub.com"
)

def is_bonfire_url(url: str) -> bool:
    """Checks whether a URL belongs to Bonfire."""

    try:
        parsed = urlparse(url)

        if parsed.scheme != "https":
            return False

        if parsed.username or parsed.password:
            return False

        if parsed.port not in (None, 443):
            return False

        hostname = (parsed.hostname or "").lower()

        return any(
            hostname == domain
            or hostname.endswith("." + domain)
            for domain in BONFIRE_DOMAINS
        )

    except ValueError:
        return False

def restrict_bonfire_requests(
    route,
    intervention_manager=None,
):
    """Blocks requests outside supported public domains"""

    url = route.request.url

    if not is_bonfire_url(url):
        route.abort()
        return

    try:
        validate_public_url(url)

        if intervention_manager is not None:
            intervention_manager.require_access_allowed(
                provider="euna_bonfire",
                portal_hostname=urlparse(url).hostname,
            )

    except (ValueError, OSError, ManualInterventionRequired):
        route.abort()
        return

    except Exception:
        route.abort()
        raise

    route.continue_()

@contextmanager
def browser_page(intervention_manager=None):
    """Creates an isolated browser page for inspection"""

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
        )

        try:
            context = browser.new_context(
                accept_downloads=False,
                ignore_https_errors=False,
                service_workers="block",
            )

            try:
                context.route(
                    "**/*", 
                    lambda route: restrict_bonfire_requests(
                        route,
                        intervention_manager,
                    ),
                )
                page = context.new_page()

                page.set_default_timeout(15000)
                page.set_default_navigation_timeout(30000)

                yield page

            finally:
                context.close()

        finally:
            browser.close()