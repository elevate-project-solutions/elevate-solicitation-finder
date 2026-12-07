"""Coordinates manual intervention and automated access"""

from app.collectors.portal_sessions.intervention import (
    ManualIntervention,
    ManualInterventionRequired,
    get_intervention_reason,
)


class InterventionManager:
    """Prevents automated access intervention is required."""

    def __init__(self, storage):
        self.storage = storage

    def require_access_allowed(
        self,
        *,
        provider: str,
        portal_hostname: str,
    ) -> None:
        intervention = self.storage.get_blocking(
            provider=provider,
            portal_hostname=portal_hostname,
        )

        if intervention is not None:
            raise ManualInterventionRequired(
                f"Intervention {intervention.id} blocks "
                f"automated access: {intervention.reason.value}"
            )

    def record_access_result(
        self,
        *,
        provider: str,
        portal_hostname: str,
        access_status: str,
        session_id: int | None = None,
    ) -> ManualIntervention | None:
        reason = get_intervention_reason(access_status)

        if reason is None:
            return None

        return self.storage.create(
            provider=provider,
            portal_hostname=portal_hostname,
            reason=reason,
            session_id=session_id,
        )

    def handle_access_result(
        self,
        *,
        provider: str,
        portal_hostname: str,
        access_status: str,
        session_id: int | None = None
    ) -> None:
        intervention = self.record_access_result(
            provider=provider,
            portal_hostname=portal_hostname,
            access_status=access_status,
            session_id=session_id,
        )

        if intervention is not None:
            raise ManualInterventionRequired(
                f"Intervention {intervention.id} created "
                f"or already exists: "
                f"{intervention.reason.value}"
            )