import re
from urllib.parse import urlparse, urlunparse

from playwright.sync_api import Error as PlaywrightError

from app.collectors.external_portal_checker import (
    CAPTCHA_INDICATORS,
    MFA_INDICATORS,
    validate_public_url,
)
from app.collectors.portal_adapters.base import PortalAdapter
from app.collectors.portal_adapters.browser import (
    browser_page,
    is_bonfire_url,
)
from app.collectors.portal_adapters.models import (
    PortalInspection,
    PortalOpportunity,
)
from app.collectors.portal_sessions.intervention import (
    ManualInterventionRequired,
)

BOT_PROTECTION_INDICATORS = (
    "performing security verification",
    "verify you are human",
    "checking your browser",
    "complete the security check",
    "just a moment",
)

LOGIN_INDICATORS = (
    "log in to your euna procurement account",
    "authentication required",
    "you must log in",
    "you must sign in",
    "log in to download",
    "sign in to download",
)

REGISTRATION_INDICATORS = (
    "registration required",
    "registration is required",
    "register to download",
    "register to access documents",
)

def sanitize_destination_url(
    url: str,
) -> str | None:
    """Returns a non sensitive navigation destination"""

    try:
        parsed = urlparse(url)

        if not is_bonfire_url(url):
            return None

        path = parsed.path

        if not re.fullmatch(
            r"/(?:portal/?|login/?|"
            r"opportunities/\d+/?|"
            r"projects/\d+/details/?)",
            path,
        ):
            path = "/"

        return urlunparse(
            (
                "https",
                parsed.hostname,
                path,
                "",
                "",
                "",
            )
        )

    except ValueError:
        return None

def detect_access_restriction(
        url: str,
        title: str,
        body_text: str,
        http_status: int | None = None,
) -> tuple[str, str] | None:
    """Identifies access restrictions on rendered pages"""

    parsed = urlparse(url)
    hostname = (parsed.hostname or "").lower()

    page_text = " ".join(
        f"{title} {body_text}".lower().split()
    )

    for indicator in CAPTCHA_INDICATORS:
        if indicator in page_text:
            return (
                "captcha_required",
                f"Page indicator: {indicator}",
            )

    for indicator in MFA_INDICATORS:
        if indicator in page_text:
            return (
                "mfa_required",
                f"Page indicator: {indicator}",
            )

    for indicator in BOT_PROTECTION_INDICATORS:
        if indicator in page_text:
            return(
                "bot_protection",
                f"Page indicator: {indicator}",
            )

    if (
        hostname == "account.bonfirehub.com"
        and parsed.path.rstrip("/") == "/login"
    ):
        return (
            "login_required",
            "Redirected to Euna authentication page",
        )

    if http_status == 401:
        return (
            "login_required",
            "HTTPS 401 Unauthorized",
        )

    if http_status == 403:
        return(
            "restricted",
            "HTTP 403 Forbidden",
        )

    for indicator in REGISTRATION_INDICATORS:
        if indicator in page_text:
            return (
                "registration_required",
                f"Page indicator: {indicator}",
            )

    for indicator in LOGIN_INDICATORS:
        if indicator in page_text:
            return(
                "login_required",
                f"Page indicator: {indicator}",
            )

    return None

def normalize_text(value: str) -> str:
    """Normalizes text for conservative matching"""

    return " ".join(value.casefold().split())

def match_opportunity(
        opportunities: list[PortalOpportunity],
        solicitation_number: str | None = None,
        solicitation_title: str | None = None,
) -> tuple[PortalOpportunity | None, str | None]:
    """Finds a unique matching procurement opportunity."""

    if solicitation_number and solicitation_number.strip():
        number = normalize_text(solicitation_number)

        matches = [
            opportunity
            for opportunity in opportunities
            if normalize_text(
                opportunity.reference_number
            ) == number
        ]

        if len(matches) == 1:
            return matches[0], "reference_number"

        if len(matches) > 1:
            return None, "ambiguous_reference_number"

        return None, "reference_number_not_found"

    if solicitation_title and solicitation_title.strip():
        title = normalize_text(solicitation_title)

        matches = [
            opportunity
            for opportunity in opportunities
            if normalize_text(opportunity.title) == title
        ]

        if len(matches) == 1:
            return matches[0], "title"

        if len(matches) > 1:
            return None, "ambiguous_title"

    return None, "not_found"

def get_project_id(url: str) -> str | None:
    """Extracts the project identifier from a Bonfire URL."""

    path = urlparse(url).path

    match = re.fullmatch(
        r"/(?:opportunities/(\d+)|projects/(\d+)/details)/?",
        path,
    )

    if match:
        return match.group(1) or match.group(2)

    return None

def get_listing_url(url: str) -> str:
    """Returns the agency's public opportunity listing"""

    parsed = urlparse(url)

    return (
        f"https://{parsed.hostname}"
        "/portal/?tab=openOpportunities"
    )

def extract_opportunities(page) -> list[PortalOpportunity]:
    """Extracts opportunities from the render listing"""

    rows = page.locator("tr:visible").evaluate_all(
        """
        rows => rows.map(row => ({
            cells: Array.from(
                row.querySelectorAll("td")
            ).map(cell => cell.innerText.trim()),
            links: Array.from(
                row.querySelectorAll("a[href]")
            ).map(link => ({
                text: link.innerText.trim(),
                href: link.href
            }))
        }))
        """
    )

    opportunities = {}

    for row in rows:
        cells = row["cells"]

        if len(cells) < 3:
            continue

        for link in row["links"]:
            if link["text"] != "View Opportunity":
                continue

            url = link["href"]

            if not is_bonfire_url(url):
                continue

            if urlparse(url).hostname != urlparse(
                page.url
            ).hostname:
                continue

            if not re.fullmatch(
                r"/opportunities/\d+/?",
                urlparse(url).path,
            ):
                continue

            opportunity = PortalOpportunity(
                reference_number=cells[1],
                title=cells[2],
                url=url,
            )

            opportunities[
                (
                    opportunity.reference_number,
                    opportunity.title,
                    opportunity.url,
                )
            ] = opportunity

    return list(opportunities.values())

def inspect_page_access(page, response):
    """Classifies access to a rendered Bonfire page"""

    status = response.status if response else None

    title = page.title()
    body = page.locator("body").inner_text()

    restriction = detect_access_restriction(
        page.url,
        title,
        body,
        status,
    )

    if restriction:
        return restriction

    if status in (404, 410):
        return "unavailable", f"HTTP {status}"

    if status is None:
        return "unknown", "No navigation response"

    if not 200 <= status < 300:
        return "http_error", f"HTTP {status}"

    return "reachable", "Rendered HTML page accessible"

class BonfireAdapter(PortalAdapter):
    """Inspects public Euna Bonfire opportunities"""

    provider = "euna_bonfire"

    def _require_access_allowed(
        self,
        url: str,
    ) -> None:
        """Checks for an existing blocking intervention"""

        if self.intervention_manager is None:
            return

        hostname = urlparse(url).hostname

        if not hostname:
            raise ValueError("Missing portal hostname")

        self.intervention_manager.require_access_allowed(
            provider=self.provider,
            portal_hostname=hostname,
        )

    def _record_access_result(
        self,
        url: str,
        access_status: str,
    ) -> None:
        """Persists detected portal access barriers"""

        if self.intervention_manager is None:
            return

        hostname = urlparse(url).hostname

        if not hostname:
            raise ValueError("Missing portal hostname")

        self.intervention_manager.record_access_result(
            provider=self.provider,
            portal_hostname=hostname,
            access_status=access_status,
        )

    def inspect(
            self,
            url: str,
            solicitation_number: str | None = None,
            solicitation_title: str | None = None,
    ) -> PortalInspection:

        destination_url = None
        project = None
        match_method = None

        try:
            if not is_bonfire_url(url):
                raise ValueError("Unsupported Bonfire URL")

            validate_public_url(url)

            listing_url = get_listing_url(url)

            validate_public_url(listing_url)

            self._require_access_allowed(listing_url)

            with browser_page(
                intervention_manager=self.intervention_manager,
            ) as page:
                response = page.goto(
                    listing_url,
                    wait_until="domcontentloaded",
                )

                destination_url = sanitize_destination_url(
                    page.url
                )

                access_status, evidence = inspect_page_access(
                    page,
                    response,
                )

                self._record_access_result(
                    page.url,
                    access_status,
                )

                if (
                    urlparse(page.url).hostname
                    != urlparse(listing_url).hostname
                ):
                    self._record_access_result(
                        listing_url,
                        access_status,
                    )

                if access_status != "reachable":
                    return PortalInspection(
                        provider=self.provider,
                        source_url=url,
                        destination_url=destination_url,
                        access_status=access_status,
                        access_evidence=evidence,
                    )

                page.get_by_role(
                    "link",
                    name="View Opportunity",
                    exact=True,
                ).first.wait_for(
                    state="visible",
                    timeout=10000,
                )

                opportunities = extract_opportunities(page)

                project, match_method = match_opportunity(
                    opportunities,
                    solicitation_number,
                    solicitation_title,
                )

                if project is None:
                    return PortalInspection(
                        provider=self.provider,
                        source_url=url,
                        destination_url=destination_url,
                        access_status="unresolved",
                        project_match_method=match_method,
                        access_evidence=(
                            "No unique matching opportunity "
                            "in visible public listing"
                        ),
                    )

                source_project_id = get_project_id(url)

                if (
                    source_project_id is not None
                    and source_project_id
                    != get_project_id(project.url)
                ):
                    return PortalInspection(
                        provider=self.provider,
                        source_url=url,
                        destination_url=destination_url,
                        access_status="unresolved",
                        access_evidence=(
                            "Source project identifier "
                            "conflicts with listing match"
                        ),
                    )

                validate_public_url(project.url)

                self._require_access_allowed(project.url)

                response = page.goto(
                    project.url,
                    wait_until="domcontentloaded",
                )

                destination_url = sanitize_destination_url(
                    page.url
                )

                access_status, evidence = inspect_page_access(
                    page,
                    response,
                )

                self._record_access_result(
                    page.url,
                    access_status,
                )

                if (
                    urlparse(page.url).hostname
                    != urlparse(project.url).hostname
                ):
                    self._record_access_result(
                        project.url,
                        access_status,
                    )

                document_status = (
                    "not_verified"
                    if access_status == "reachable"
                    else "not_accessible"
                )

                return PortalInspection(
                    provider=self.provider,
                    source_url=url,
                    destination_url=destination_url,
                    access_status=access_status,
                    project_url=project.url,
                    project_title=project.title,
                    project_number=project.reference_number,
                    project_match_method=match_method,
                    document_status=document_status,
                    access_evidence=evidence,
                )

        except ManualInterventionRequired:
            raise

        except (PlaywrightError, OSError, ValueError):
            return PortalInspection(
                provider=self.provider,
                source_url=url,
                destination_url=destination_url,
                access_status="check_failed",
                project_url=project.url if project else None,
                project_title=project.title if project else None,
                project_number=(
                    project.reference_number if project else None
                ),
                project_match_method=match_method,
                error_message="Portal inspection failed",
            )