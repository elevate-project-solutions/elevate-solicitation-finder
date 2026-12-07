from unittest.mock import Mock

import pytest

from app.collectors.portal_sessions.intervention import (
    InterventionReason,
    ManualInterventionRequired,
)
from app.collectors.portal_sessions.intervention_manager import (
    InterventionManager,
)

PROVIDER = "euna_bonfire"
HOSTNAME = "agency.bonfirehub.com"

def test_access_allowed():
    storage = Mock()
    storage.get_blocking.return_value = None

    manager = InterventionManager(storage)

    manager.require_access_allowed(
        provider=PROVIDER,
        portal_hostname=HOSTNAME,
    )

def test_access_blocked():
    storage = Mock()

    storage.get_blocking.return_value = Mock(
        id=1,
        reason=InterventionReason.CAPTCHA_REQUIRED,
    )

    manager = InterventionManager(storage)

    with pytest.raises(ManualInterventionRequired):
        manager.require_access_allowed(
            provider=PROVIDER,
            portal_hostname=HOSTNAME,
        )

def test_record_intervention():
    storage = Mock()
    manager = InterventionManager(storage)

    manager.record_access_result(
        provider=PROVIDER,
        portal_hostname=HOSTNAME,
        access_status="mfa_required",
    )

    storage.create.assert_called_once_with(
        provider=PROVIDER,
        portal_hostname=HOSTNAME,
        reason=InterventionReason.MFA_REQUIRED,
        session_id=None,
    )

def test_reachable_creates_no_intervention():
    storage = Mock()
    manager = InterventionManager(storage)

    result = manager.record_access_result(
        provider=PROVIDER,
        portal_hostname=HOSTNAME,
        access_status="reachable",
    )

    assert result is None
    storage.create.assert_not_called()

def test_intervention_stops_collection():
    storage = Mock()

    storage.create.return_value = Mock(
        id=1,
        reason=InterventionReason.MFA_REQUIRED,
    )

    manager = InterventionManager(storage)

    with pytest.raises(ManualInterventionRequired):
        manager.handle_access_result(
            provider=PROVIDER,
            portal_hostname=HOSTNAME,
            access_status="mfa_required",
        )