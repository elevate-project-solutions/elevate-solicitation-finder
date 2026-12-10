from datetime import UTC, datetime
from unittest.mock import MagicMock, Mock

import pytest

from app.collectors.portal_sessions.intervention import (
    InterventionReason,
    InterventionStatus,
    ManualIntervention,
)
from app.collectors.portal_sessions.intervention_resolution import (
    InterventionResolutionService,
)
from app.collectors.portal_sessions.models import (
    SessionAuthorizationError,
)


@pytest.fixture
def resolution_service(monkeypatch):
    service = InterventionResolutionService(
        MagicMock()
    )

    intervention = ManualIntervention(
        id=1,
        provider="euna_bonfire",
        portal_hostname="agency.bonfirehub.com",
        reason=InterventionReason.CAPTCHA_REQUIRED,
        status=InterventionStatus.IN_PROGRESS,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    monkeypatch.setattr(
        service,
        "_get_authorized_intervention",
        Mock(return_value=intervention),
    )

    monkeypatch.setattr(
        service,
        "_transition",
        Mock(),
    )

    return service

def test_verified_resolution(resolution_service):
    verifier = Mock(return_value=True)

    resolution_service.resolve(
        intervention_id=1,
        user_id=1,
        verify_access=verifier,
    )

    verifier.assert_called_once()

    assert (
        resolution_service._transition.call_args.kwargs[
            "new_status"
        ]
        == InterventionStatus.RESOLVED
    )

def test_unverified_resolution(resolution_service):
    with pytest.raises(
        ValueError,
        match="Portal access has not been verified",
    ):
        resolution_service.resolve(
            intervention_id=1,
            user_id=1,
            verify_access=Mock(return_value=False),
        )

    resolution_service._transition.assert_not_called()

def test_unauthorized_resolution(resolution_service):
    resolution_service._get_authorized_intervention.side_effect = (
        SessionAuthorizationError("Unauthorized")
    )

    verifier = Mock(return_value=True)

    with pytest.raises(SessionAuthorizationError):
        resolution_service.resolve(
            intervention_id=1,
            user_id = 2,
            verify_access=verifier,
        )

    verifier.assert_not_called()
    resolution_service._transition.assert_not_called()

def test_start_intervention(resolution_service):
    resolution_service.start(
        intervention_id=1,
        user_id=1,
    )

    assert (
        resolution_service._transition.call_args.kwargs[
            "new_status"
        ]
        == InterventionStatus.IN_PROGRESS
    )

def test_dismiss_intervention(resolution_service):
    resolution_service.dismiss(
        intervention_id=1,
        user_id=1,
    )

    assert (
        resolution_service._transition.call_args.kwargs[
            "new_status"
        ]
        == InterventionStatus.DISMISSED
    )

def test_reopen_intervention(resolution_service):
    resolution_service.reopen(
        intervention_id=1,
        user_id=1,
    )

    assert (
        resolution_service._transition.call_args.kwargs[
            "new_status"
        ]
        ==InterventionStatus.PENDING
    )