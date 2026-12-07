"""Authorized resolution of portal access interventions."""

from collections.abc import Callable

from sqlalchemy import text

from app.collectors.portal_sessions.intervention import (
    InterventionStatus,
    ManualIntervention,
)
from app.collectors.portal_sessions.intervention_storage import (
    row_to_intervention,
)
from app.collectors.portal_sessions.manager import (
    require_active_admin,
)
from app.collectors.portal_sessions.models import (
    SessionAuthorizationError,
)


class InterventionResolutionService:

    def __init__(self, engine):
        self.engine = engine

    def _get_authorized_intervention(
        self,
        connection,
        intervention_id,
        user_id,
    ):
        require_active_admin(connection, user_id)

        row = connection.execute(
            text(
                """
                SELECT *
                FROM portal_manual_interventions
                WHERE id = :intervention_id
                FOR UPDATE
                """
            ),
            {"intervention_id": intervention_id},
        ).mappings().one_or_none()

        if row is None:
            raise ValueError("Intervention does not exist")

        intervention = row_to_intervention(row)

        if intervention.session_id is not None:
            authorized = connection.execute(
                text(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM portal_sessions
                        WHERE id = :session_id
                        AND owner_user_id = :user_id
                    )
                    """
                ),
                {
                    "session_id": intervention.session_id,
                    "user_id": user_id,
                },
            ).scalar_one()

            if not authorized:
                raise SessionAuthorizationError(
                    "Session ownership mismatch"
                )

        return intervention

    def _transition(
        self,
        *,
        intervention_id,
        user_id,
        allowed_statuses,
        new_status,
        expected_update_at=None,
    ):
        with self.engine.begin() as connection:
            intervention = self._get_authorized_intervention(
                connection,
                intervention_id,
                user_id,
            )

            if intervention.status not in allowed_statuses:
                raise ValueError(
                    "Invalid intervention state transition"
                )

            if (
                expected_update_at is not None
                and intervention.updated_at != expected_update_at
            ):
                raise ValueError(
                    "Intervention changed during verification"
                )

            closed = new_status in {
                InterventionStatus.RESOLVED,
                InterventionStatus.DISMISSED,
            }

            connection.execute(
                text(
                    """
                    UPDAte portal_manual_interventions
                    SET status = :status,
                        updated_at = NOW(),
                        resolved_at = CASE
                            WHERE :closed THEN NOW()
                            ELSE NULL
                        END,
                        resolved_by_user_id = CASE
                            WHEN :closed THEN :user_id
                            ELSE NULL
                        END
                    WHERE id = :intervention_id
                    """
                ),
                {
                    "status": new_status.value,
                    "closed": closed,
                    "user_id": user_id,
                    "intervention_id": intervention_id,
                },
            )

            connection.execute(
                text(
                    """
                    INSERT INTO audit_logs (
                        actor_user_id,
                        action,
                        entity_type,
                        entity_id
                    )
                    VALUES (
                        :user_id,
                        :action,
                        'portal_manual_intervention',
                        :intervention_id
                    )
                    """
                ),
                {
                    "user_id": user_id,
                    "action": (
                        f"portal_intervention_{new_status.value}"
                    ),
                    "intervention_id": intervention_id,
                },
            )

    def start(self, *, intervention_id, user_id):
        self._transition(
            intervention_id=intervention_id,
            user_id=user_id,
            allowed_statuses={
                InterventionStatus.PENDING,
            },
            new_status=InterventionStatus.IN_PROGRESS,
        )

    def resolve(
        self,
        *,
        intervention_id,
        user_id,
        verify_access: Callable[[ManualIntervention], bool],
    ):
        with self.engine.begin() as connection:
            intervention = self._get_authorized_intervention(
                connection,
                intervention_id,
                user_id,
            )

            if (
                intervention.status
                != InterventionStatus.IN_PROGRESS
            ):
                raise ValueError(
                    "Intervention must be in progress"
                )

        if verify_access(intervention) is not True:
            raise ValueError(
                "Portal access has not been verified"
            )

        self._transition(
            intervention_id=intervention_id,
            user_id=user_id,
            allowed_statuses={
                InterventionStatus.IN_PROGRESS,
            },
            new_status=InterventionStatus.RESOLVED,
            expected_update_at=intervention.updated_at,
        )

    def dismiss(self, *, intervention_id, user_id):
        self._transition(
            intervention_id=intervention_id,
            user_id=user_id,
            allowed_statuses={
                InterventionStatus.PENDING,
                InterventionStatus.IN_PROGRESS,
            },
            new_status=InterventionStatus.DISMISSED,
        )

    def reopen(self, *, intervention_id, user_id):
        self._transition(
            intervention_id=intervention_id,
            user_id=user_id,
            allowed_statuses={
                InterventionStatus.DISMISSED,
            },
            new_status=InterventionStatus.PENDING,
        )