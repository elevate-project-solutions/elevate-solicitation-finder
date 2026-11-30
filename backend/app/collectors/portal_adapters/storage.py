"""Persists procurement portal inspection results"""

import json
from dataclasses import asdict

from sqlalchemy import text

from app.collectors.portal_adapters.models import PortalInspection


def save_portal_inspection(
    connection,
    external_link_id: int,
    inspection: PortalInspection,
):
    """Inserts or updates the latest portal inspection"""

    connection.execute(
        text(
            """
            INSERT INTO solicitation_portal_inspections (
                external_link_id,
                provider,
                destination_url,
                access_status,
                project_url,
                project_number,
                project_title,
                project_match_method,
                document_status,
                documents,
                access_evidence,
                error_message,
                checked_at
            )
            VALUES (
                :external_link_id,
                :provider,
                :destination_url,
                :access_status,
                :project_url,
                :project_number,
                :project_title,
                :project_match_method,
                :document_status,
                CAST(:documents as JSONB),
                :access_evidence,
                :error_message,
                NOW()
            )
            ON CONFLICT (external_link_id)
            DO UPDATE SET
                provider = EXCLUDED.provider,
                destination_url = EXCLUDED.destination_url,
                access_status = EXCLUDED.access_status,
                project_url = EXCLUDED.project_url,
                project_number = EXCLUDED.project_number,
                project_title = EXCLUDED.project_title,
                project_match_method =
                    EXCLUDED.project_match_method,
                document_status = EXCLUDED.document_status,
                documents = EXCLUDED.documents,
                access_evidence = EXCLUDED.access_evidence,
                error_message = EXCLUDED.error_message,
                checked_at = EXCLUDED.checked_at
            """
        ),
        {
            "external_link_id": external_link_id,
            "provider": inspection.provider,
            "destination_url": inspection.destination_url,
            "access_status": inspection.access_status,
            "project_url": inspection.project_url,
            "project_number": inspection.project_number,
            "project_title": inspection.project_title,
            "project_match_method": (
                inspection.project_match_method
            ),
            "document_status": inspection.document_status,
            "documents": json.dumps(
                [
                    asdict(document)
                    for document in inspection.documents
                ]
            ),
            "access_evidence": inspection.access_evidence,
            "error_message": inspection.error_message,
        },
    )