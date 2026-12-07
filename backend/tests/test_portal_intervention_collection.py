from unittest.mock import Mock, patch

from app.collectors.portal_sessions.intervention import (
    ManualInterventionRequired,
)
from scripts.collect_portal_inspections import (
    run_collection,
)


def test_blocked_portal_is_not_counted_as_failure():
    rows = [
        {
            "external_link_id": 1,
            "source_url": (
                "https://agency.bonfirehub.com/portal/"
            ),
            "provider": "euna_bonfire",
            "solicitation_number": "TEST-001",
            "title": "Test solicitation",
        }
    ]

    adapter = Mock()

    adapter.inspect.side_effect = (
        ManualInterventionRequired("Portal blocked")
    )

    with (
        patch(
            "scripts.collect_portal_inspections."
            "get_pending_links",
            return_value=rows,
        ),
        patch(
            "scripts.collect_portal_inspections."
            "get_adapter",
            return_value=adapter,
        ),
        patch(
            "scripts.collect_portal_inspections."
            "save_portal_inspection"
        ) as save,
        patch(
            "scripts.collect_portal_inspection."
            "time.sleep"
        ),
    ):
        inspected, failures = run_collection(limit=5)

    assert inspected == 0
    assert failures == 0

    adapter.inspect.assert_called_once()
    save.assert_not_called()

    