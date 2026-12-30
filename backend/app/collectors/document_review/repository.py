import json

from sqlalchemy import text

from app.collectors.document_review.models import (
    ReviewObservation,
    ReviewStatus,
)

def write_audit_log(
    connection,
    *,
    task_id: int,
    action: str,
    actor_user_id: int | None,
    details: dict,
) -> None:
    connection.execute(
        text("""
            INSERT INTO audit_logs (
                actor_user_id,
                action,
                entity_type,
                entity_id,
                details
            )
            VALUES (
                :actor_user_id,
                :action,
                'document_review_task',
                :task_id,
                CAST(:details AS JSONB)
            )
        """),
        {
            "actor_user_id": actor_user_id,
            "action": action,
            "task_id": task_id,
            "details": json.dumps(details),
        }
    )

def should_reopen(
    existing,
    observation: ReviewObservation,
) -> bool:
    if existing["status"] not in (
        ReviewStatus.RESOLVED,
        ReviewStatus.DISMISSED,
    ): 
        return False

    return (
        not existing["is_current"]
        or existing["issue_type"] != observation.issue_type
        or existing["document_version_id"]
            != observation.document_version_id
        or existing["evidence"] != observation.evidence
    )

def save_observation(
    connection,
    observation: ReviewObservation,
) -> str:
    existing = connection.execute(
        text("""
            SELECT *
            FROM document_review_tasks
            WHERE issue_key = :issue_key
            FOR UPDATE
        """),
        {"issue_key": observation.issue_key},
    ).mappings().one_or_none()

    parameters = {
        "solicitation_id": observation.solicitation_id,
        "issue_key": observation.issue_key,
        "issue_type": observation.issue_type.value,
        "evidence": observation.evidence,
        "document_id": observation.document_id,
        "document_version_id": observation.document_version_id,
        "external_link_id": observation.external_link_id,
    }

    if existing is None:
        task_id = connection.execute(
            text("""
                INSERT INTO document_review_tasks (
                    solicitation_id,
                    issue_key,
                    issue_type,
                    evidence,
                    document_id,
                    document_version_id,
                    external_link_id
                )
                VALUES (
                    :solicitation_id,
                    :issue_key,
                    :issue_type,
                    :evidence,
                    :document_id,
                    :document_version_id,
                    :external_link_id
                )
                RETURNING id
            """),
            parameters,
        ).scalar_one()

        write_audit_log(
            connection,
            task_id=task_id,
            action="document_review_created",
            actor_user_id=None,
            details={"issue_type": observation.issue_type.value},
        )

        return "created"

    reopen = should_reopen(existing, observation)

    parameters["reopen"] = reopen

    connection.execute(
        text("""
            UPDATE document_review_tasks
            SET
                issue_type = :issue_type,
                evidence = :evidence,
                document_version_id = :document_version_id,
                is_current = TRUE,
                last_detected_at = clock_timestamp(),
                updated_at = clock_timestamp(),
                
                status = CASE
                    WHEN :reopen THEN 'open'
                    ELSE status
                END,
                
                assigned_user_id = CASE
                    WHEN :reopen THEN NULL
                    ELSE assigned_user_id
                END,
                
                closed_at = CASE
                    WHEN :reopen THEN NULL
                    ELSE closed_at
                END,
                
                closed_by_user_id = CASE
                    WHEN :reopen THEN NULL
                    ELSE closed_by_user_id
                END,
                
                resolution_note = CASE
                    WHEN :reopen THEN NULL
                    ELSE resolution_note
                END,
                
            WHERE issue_key = :issue_key
        """),
        parameters,
    )

    if reopen:
        write_audit_log(
            connection,
            task_id=existing["id"],
            action="document_review_reopened",
            actor_user_id=None,
            details={
                "previous_status": existing["status"],
                "previous_resolution": existing["resolution_note"],
                "issue_type": observation.issue_type.value,
            },
        )

        return "reopened"

    return "updated"

def mark_inactive_observations(
    connection,
    *,
    observed_keys: list[str],
    solicitation_id: int | None = None,
) -> int:
    result = connection.execute(
        text("""
            UPDATE document_review_tasks
            SET
                is_current = FALSE,
                updated_at = clock_timestamp()
            WHERE is_current = TRUE
                AND NOT (
                    issue_key = ANY(
                        CAST(:observed_keys AS TEXT[])
                    )
                )
                AND (
                    CAST(:solicitation_id AS BIGINT) IS NULL
                    OR solicitation_id = :solicitation_id
                )
        """),
        {
            "observed_keys": observed_keys,
            "solicitation_id": solicitation_id,
        },
    )

    return result.rowcount