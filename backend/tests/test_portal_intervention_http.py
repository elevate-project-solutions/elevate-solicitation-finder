from unittest.mock import Mock, patch

import pytest

from app.collectors.external_portal_checker import (
    check_external_link,
)
from app.collectors.portal_sessions.intervention import (
    ManualInterventionRequired,
)


def test_blocked_portal_receives_no_request():
    manager = Mock()

    manager.require_access_allowed.side_effect = (
        ManualInterventionRequired("Portal blocked")
    )

    with (
        patch(
            "app.collectors.external_portal_checker."
            "validate_public_url"
        ),
        patch(
            "app.collectors.external_portal_checker."
            "requests.Session"
        ) as session_class,
    ):
        session = session_class.return_value

        with pytest.raises(ManualInterventionRequired):
            check_external_link(
                "https://agency.bonfirehub.com",
                intervention_manager=manager,
            )

        session.get.assert_not_called()