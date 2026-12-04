"""Database storage for portal manual interventions"""

from sqlalchemy import text

from app.collectors.portal_sessions.intervention import (
    InterventionReason,
    InterventionStatus,
    ManualIntervention,
)

def row_to_intervention(row) -> ManualIntervention:
    values = dict(row)

    values["reason"] = InterventionReason(values["reason"])
    values["status"] = InterventionReason(values["status"])

    return ManualIntervention(**values)

class InterventionStorage:
    """Persists and retrieves portal intervention records"""

    def __init__(self, engine):
        self.engine = engine

    def create(
        self,
        *,
        provider: str,
        portal_hostname: str,
        reason: InterventionReason,
        session_id: int | None = None,
    ) -> ManualIntervention:
        hostname = portal_hostname.lower().strip():

        if not hostname or not provider.strip():
            raise ValueError("Provider and hostname are required")

        with self.engine.begin() as connection:
            if session_id is not None:
                matches = connection.execute(
                    text(
                        """
                        SELECT EXISTS (
                            SELECT 1
                            FROM portal_sessions
                            WHERE id = :session_id
                                AND provider = :provider
                                AND portal_hostname = :hostname
                        )
                        """
                    ),
                    {
                        "session_id": session_id,
                        "provider": provider,
                        "hostname": hostname,
                    },
                ).scalar_one()

                if not matches:
                    raise ValueError("Session scope mismatch")

            row = connection.execute(
                text(
                    """
                    INSERT INTO portal_manual_interventions (
                        provider,
                        portal_hostname,
                        reason,
                        session_id,
                        status
                    )
                    VALUES (
                        :provider,
                        :hostname,
                        :reason,
                        :session_id,
                        'pending'
                    )
                    ON CONFLICT (
                        provider,
                        portal_hostname
                    )
                    WHERE status IN (
                        'pending',
                        'in_progress',
                        'dismissed'
                    )
                    DO UPDATE SET
                        updated_at = NOW()
                    RETURNING *
                    """
                ),
                {
                    "provider": provider,
                    "hostname": hostname,
                    "reason": reason.value,
                    "session_id": session_id,
                },
            ).mappings().one()

            return row_to_intervention(row)

    def get_blocking(
        self,
        *,
        provider: str,
        portal_hostname: str,
    ) -> ManualIntervention | None:
        with self.engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT *
                    FROM portal_manual_interventions
                    WHERE provider = :provider
                        AND portal_hostname = :hostname
                        AND status IN (
                            'pending',
                            'in_progress',
                            'dismissed
                        )
                    """
                ),
                {
                    "provider": provider,
                    "hostname": portal_hostname.lower().strip(),
                },
            ).mappings().one_or_none()

            if row is None:
                return None

            return row_to_intervention(row)

    def list_blocking(self) -> list[ManualIntervention]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT *
                    FROM portal_manual_interventions
                    WHERE status IN (
                        'pending',
                        'in_progress',
                        'dismissed'
                    )
                    ORDER BY created_at ASC
                    """
                )
            ).mappings().all()

            return [
                row_to_intervention(row)
                for row in rows
            ]