"""Tests for intervention aware external link collection"""

from unittest.mock import Mock, patch

from app.collectors.portal_sessions.intervention import (
    ManualInterventionRequired,
)
from scripts.collect_esbd_external_links import (
    check_solicitation_links,
)


def test_blocked_link_does_not_interrupt_collection():
    manager = Mock()

    blocked_link = Mock()
    accessible_link = Mock()
    accessible_result = Mock()

    with patch(
        "scripts.collect_esbd_external_links."
        "check_discovered_link",
        side_effect=[
            ManualInterventionRequired("Portal blocked"),
            accessible_result,
        ],
    ) as check:
        results = check_solicitation_links(
            [blocked_link, accessible_link],
            intervention_manager=manager,
        )

    assert check.call_count == 2

    assert results == [
        (accessible_link, accessible_result),
    ]

def test_manager_passed_to_each_link():
    manager = Mock()
    link = Mock()
    result = Mock()

    with patch(
        "scripts.collect_esbd_external_links."
        "check_discovered_link",
        return_value=result,
    ) as check:
        results = check_solicitation_links(
            [link],
            intervention_manager=manager,
        )

    check.assert_called_once_with(
        link,
        intervention_manager=manager,
    )

    assert results == [(link, result)]

def test_all_links_blocked():
    manager = Mock()

    with patch(
        "scripts.collect_esbd_external_links."
        "check_discovered_link",
        side_effect=ManualInterventionRequired(
            "Portal blocked"
        ),
    ):
        results = check_solicitation_links(
            [Mock(), Mock()],
            intervention_manager=manager,
        )

    assert results == []

def test_empty_link_collection():
    manager = Mock()

    results = check_solicitation_links(
        [],
        intervention_manager=manager,
    )

    assert results == []

def test_access_barrier_result_is_preserved():
    manager = Mock()
    link = Mock()

    result = Mock(
        access_status="captcha_required",
    )

    with patch(
        "scripts.collect_esbd_external_links."
        "check_discovered_link",
        return_value=result,
    ):
        results = check_solicitation_links(
            [link],
            intervention_manager=manager,
        )

    assert results == [(link, result)]