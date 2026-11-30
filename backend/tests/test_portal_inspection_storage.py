import json
from unittest.mock import MagicMock

from app.collectors.portal_adapters.models import PortalInspection
from app.collectors.portal_adapters.storage import (
    save_portal_inspection,
)

def test_save_portal_inspection():
    connection = MagicMock()

    inspection = PortalInspection(
        provider="euna_bonfire",
        source_url="https://txdot.bonfirehub.com/portal",
        destination_url=(
            "https://txdot.bonfirehub.com/opportunities/123"
        ),
        access_status="bot_protection",
        project_url=(
            "https://txdot.bonfirehub.com/opportunities/123"
        ),
        project_number="ABC123",
        project_title="Test Project",
        project_match_method="reference_number",
        document_status="not_accessible",
        access_evidence="Security verification",
    )

    save_portal_inspection(
        connection,
        123,
        inspection,
    )
