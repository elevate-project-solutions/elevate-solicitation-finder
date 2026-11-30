import pytest
from contextlib import contextmanager
from unittest.mock import MagicMock

from app.collectors.portal_adapters.bonfire import (
    detect_access_restriction,
)
from app.collectors.portal_adapters.bonfire import (
    get_listing_url,
    get_project_id,
    match_opportunity,
)
from app.collectors.portal_adapters.models import PortalOpportunity
from app.collectors.portal_adapters.registry import get_adapter
from app.collectors.portal_adapters.browser import is_bonfire_url
from app.collectors.portal_adapters import bonfire

@pytest.mark.parametrize(
    "url,title,body,status,expected",
    [
        (
            "https://txdot.bonfirehub.com/portal/",
            "Open Opportunities",
            "Log in Register Procurment Portal",
            200,
            None,
        ),
        (
            "https://account.bonfirehub.com/login?flow=123",
            "Euna Procurement Login Page",
            "Email Address Continue",
            200,
            "login_required"
        ),
        (
            "https://txdot.bonfirehub.com/opportunities/263845",
            "Just a moment...",
            "Performing security verification",
            403,
            "bot_protection",
        ),
        (
            "https://txdot.bonfirehub.com/opportunities/123",
            "Forbidden",
            "Access denied",
            403,
            "restricted",
        ),
        (
            "https://txdot.bonfirehub.com/opportunities/123",
            "Project Documents",
            "Registration is required",
            200,
            "registration_required",
        ),
        (
            "https://txdot.bonfirehub.com/opportunities/123",
            "Project Documents",
            "Project description and important dates",
            200,
            None,
        ),
    ],
)
def test_detect_access_restriction(
    url,
    title,
    body,
    status,
    expected,
):
    result = detect_access_restriction(
        url,
        title,
        body,
        status
    )

    if expected is None:
        assert result is None
    else:
        assert result is not None
        assert result[0] == expected

@pytest.fixture
def opportunities():
    return [
        PortalOpportunity(
            reference_number="60130000103114",
            title="Plumbing Maintenance - FTW",
            url=(
                "https://txdot.bonfirehub.com"
                "/opportunities/263845"
            ),
        ),
        PortalOpportunity(
            reference_number="601320000071816",
            title="Plumbing Maintenance - SAT",
            url=(
                "https://txdot.bonfirehub.com"
                "/opportunities/263846"
            ),
        ),
    ]

def test_matches_reference_number(opportunities):
    result, method = match_opportunity(
        opportunities,
        solicitation_number="60130000103114",
    )

    assert result == opportunities[0]
    assert method == "reference_number"

def test_matches_normalized_title(opportunities):
    result, method = match_opportunity(
        opportunities,
        solicitation_title=" PLUMBING Maintenance - FTW ",
    )

    assert result == opportunities[0]
    assert method == "title"

def test_rejects_unknown_reference_number(opportunities):
    result, method = match_opportunity(
        opportunities,
        solicitation_number="INVALID",
        solicitation_title="Plumbing Maintenance - FTW",
    )

    assert result is None
    assert method == "reference_number_not_found"

def test_rejects_partial_title(opportunities):
    result, method = match_opportunity(
        opportunities,
        solicitation_title="Plumbing Maintenance",
    )

    assert result is None
    assert method == "not_found"

def test_rejects_ambigous_title(opportunities):
    opportunities.append(
        PortalOpportunity(
            reference_number="OTHER",
            title=opportunities[0].title,
            url=(
                "https://txdot.bonfirehub.com"
                "/oppotunities/999999"
            ),
        )
    )

    result, method = match_opportunity(
        opportunities,
        solicitation_title=opportunities[0].title,
    )

    assert result is None
    assert method == "ambiguous_title"

def test_rejects_ambiguous_reference_number(opportunities):
    opportunities.append(
        PortalOpportunity(
            reference_number=opportunities[0].reference_number,
            title="Another project",
            url=(
                "https://txdot.bonfirehub.com"
                "/opportunities/999999"
            ),
        )
    )

    result, method = match_opportunity(
        opportunities,
        solicitation_number=opportunities[0].reference_number,
    )

    assert result is None
    assert method == "ambiguous_reference_number"

def test_empty_opportunity_listing():
    result, method = match_opportunity(
        [],
        solicitation_number="123",
    )

    assert result is None
    assert method == "reference_number_not_found"

@pytest.mark.parametrize(
    "path,expected",
    [
        ("/opportunities/263845", "263845"),
        ("/projects/263845/details", "263845"),
        ("/portal/", None),
        ("/login", None),
        ("/opportunities/invalid", None),
    ],
)
def test_get_project_id(path, expected):
    url = f"https://txdot.bonfirehub.com{path}"

    assert get_project_id(url) == expected

def test_get_listing_url():
    url = (
        "https://txdot.bonfirehub.com"
        "/opportunities/263845"
    )

    assert get_listing_url(url) == (
        "https://txdot.bonfirehub.com"
        "/portal/?tab=openOpportunities"
    )

def test_registry_returns_bonfire_adapter():
    adapter = get_adapter("euna_bonfire")

    assert adapter is not None
    assert adapter.provider == "euna_bonfire"

def test_registry_rejects_unsupported_provider():
    assert get_adapter("unsupported") is None

@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://txdot.bonfirehub.com/portal/", True),
        ("https://account.bonfirehub.com/login", True),
        ("https://example.gobonfire.com/", True),
        ("http://txdog.bonfirehub.com/", False),
        ("https://bonfirehub.com.example.com/",False),
        ("https://fakebonfirehub.com/", False),
        ("https://localhost/", False),
        ("https://127.0.0.1/", False),
        ("https://user@txdot.bonfirehub.com/", False),
        ("https://txdot.bonfirehub.com:8080/", False),
    ],
)
def test_bonfire_url_validation(url, expected):
    assert is_bonfire_url(url) == expected

def test_adapter_preserves_restricted_project(
    monkeypatch,
    opportunities,
):
    page = MagicMock()

    listing_url = (
        "https://txdot.bonfirehub.com"
        "/portal/?tab=openOpportunities"
    )

    project_url = opportunities[0].url

    def navigate(url, **kwargs):
        page.url = url
        return MagicMock()

    page.goto.side_effect = navigate

    @contextmanager
    def fake_browser_page():
        yield page

    access_check = MagicMock(
        side_effect=[
            ("reachable", "Public listing"),
            ("bot_protection", "Security verification"),
        ]
    )

    monkeypatch.setattr(
        bonfire,
        "browser_page",
        fake_browser_page,
    )

    monkeypatch.setattr(
        bonfire,
        "validate_public_url",
        MagicMock(),
    )

    monkeypatch.setattr(
        bonfire,
        "inspect_page_access",
        access_check,
    )

    monkeypatch.setattr(
        bonfire,
        "extract_opportunities",
        lambda page: opportunities,
    )

    result = bonfire.BonfireAdapter().inspect(
        listing_url,
        solicitation_number=opportunities[0].reference_number,
    )

    assert result.access_status == "bot_protection"
    assert result.project_url == project_url
    assert result.document_status == "not_accessible"
    assert result.project_match_method == "reference_number"
    assert result.documents == []
    assert page.goto.call_count == 2