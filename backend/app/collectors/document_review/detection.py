from sqlalchemy import text

from app.collectors.document_review.models import (
    ReviewIssueType,
    ReviewObservation,
)

def detect_review_issues(
    connection,
    *,
    min_days: int = 30,
    max_attempts: int = 3,
    solicitation_id: int | None = None,
) -> list[ReviewObservation]:
    rows = connection.execute(
        text("""
            WITH eligible AS (
                SELECT id
                FROM solicitations
                WHERE source = 'texas_esbd'
                    AND LOWER(TRIM(status))
                        IN ('open', 'unknown')
                    AND due_at >
                        NOW() + :min_days * INTERVAL '1 day'
                    AND (
                        CAST(:solicitation_id AS BIGINT) IS NULL
                        OR id = :solicitation_id
                    )
            ),
            
            latest_documents AS (
                SELECT
                    sd.id AS document_id,
                    sd.solicitation_id,
                    dv.id AS document_version_id,
                    dv.download_status,
                    dv.download_retryable,
                    dv.download_attempt_count,
                    dv.next_download_attempt_at
                FROM solicitation_documents sd
                JOIN eligible e
                    ON e.id = sd.solicitation_id
                LEFT JOIN LATERAL (
                    SELECT *
                    FROM document_versions
                    WHERE document_id = sd.id
                    ORDER BY version_number DESC
                    LIMIT 1
                ) dv ON TRUE
            )
            
            -- No discovered documents after successful discover.
            SELECT
                e.id AS solicitation_id,
                'solicitation:' || e.id || ':missing' AS issue_key,
                'no_documents_discovered' AS issue_type,
                'Discovery completed without document reocrds'
                    AS evidence,
                CAST(NULL AS BIGINT) AS document_id,
                CAST(NULL AS BIGINT) AS document_version_id,
                CAST(NULL AS BIGINT) AS external_link_id
            FROM eligible e
            JOIN solicitation_addendum_checks c
                ON c.solicitation_id = e.id
            WHERE c.status = 'success'
                AND NOT EXISTS (
                    SELECT 1
                    FROM solicitation_documents sd
                    WHERE sd.solcitation_id = e.id
                )
                
            UNION ALL
            
            -- Discovery has stopped and needs review.
            SELECT
                e.id,
                'solicitation:' || e.id || ':discovery',
                'discovery_failed',
                'Attachement discovery paused: ' || c.status,
                NULL,
                NULL,
                NULL,
            FROM eligible e
            JOIN solicitation_addendum_checks c
                ON c.solicitation_id = e.id
            WHERE c.status IN ('failed', 'blocked')
                AND c.next_check_at IS NULL
                
            UNION ALL
            
            -- Latest document version has an unresolved problem.
            SELECT
                d.solicitation_id,
                'document:' || d.document_id || ':acquisition',
                CASE
                    WHEN d.download_status = 'blocked'
                        THEN 'download_blocked'
                    WHEN d.download_status = 'unsupported'
                        THEN 'unsupported_document'
                    ELSE 'download_failed'
                END,
                CASE
                    WHEN d.document_version_id IS NULL
                        THEN 'Document has no version record'
                    ELSE
                        'Latest download status: '
                        || d.download_status
                        
                END,
                d.document_id,
                d.document_version_id,
                NULL
            FROM latest_documents d
            WHERE d.document_version_id IS NULL
                OR d.download_status IN (
                    'blocked',
                    'unsupported'
                )
                OR (
                    d.download_status = 'failed'
                    AND (
                        d.download_retryable = FALSE
                        OR d.download_attempt_count >= :max_attempts
                        OR d.next_download_attempt_at IS NULL
                    )
                )
            
            UNION ALL
            
            --External portal access requires investigation.
            SELECT
                l.solicitation_id,
                'link:' || l.id || ':access',
                'portal_access_required',
                'Portal or document access requires review',
                NULL,
                NULL,
                l.id
            FROM solicitation_external_links l
            JOIN eligible e
                ON e.id = l. solicitation_id
            LEFT JOIN solicitation_portal_inspections p
                ON p.external_link_id = l.id
            LEFT JOIN solicitation_external_link_checks c
                ON c.solicitation_id = l.solicitation_id
            WHERE p.document_status = 'not accessible'
                OR p.access_status IN (
                    'login_required',
                    'registration_required',
                    'restricted',
                    'bot_protection',
                    'unavailable'
                )
                OR (
                    (
                        p.checked_at IS NULL
                        OR l.check_at >= p.checked_at
                    )
                    AND l.access_status IN (
                        'login_required',
                        'registration_required',
                        'restricted',
                        'bot_protection',
                        'unavailable'
                    )
                )
                OR (
                    l.access_status = 'check_failed'
                    AND c.last_status = 'failed'
                    AND c.next_retry_at IS NULL
                )
                
            UNION ALL
            
            -- Archive extraction was incomplete.
            SELECT
                d.solicitation_id,
                'document:' || d.document_id || ':archive',
                'archive_incomplete',
                'Archive extraction status: ' || a.status,
                d.document_id,
                d.document_version_id,
                NULL
            FROM latest_documents d
            JOIN document_archive_extractions a
                ON a.parent_version_id = d.document_version_id
            WHERE a.status = 'partial'
                OR (
                    a.status = 'failed'
                    AND a.next_retry_at IS NULL
                )
                OR a.status = 'rejected'
                
            UNION ALL
            
            -- An addendum recheck has been paused.
            SELECT
                d.solicitation_id,
                'document:' || d.document_id || ':addendum_refresh',
                'addendum_refresh_failed',
                'Addedum recheck paused: ' || c.status,
                d.document_id,
                c.last_checked_version_id,
                NULL
            FROM latest_documents d
            JOIN addendum_document_checks c
                ON c.document_id = d.document_id
            WHERE c.status IN (
                'failed',
                'blocked',
                'unsupported'
            )
            AND c.next_check_at IS NULL
        """),
        {
            "min_days": min_days,
            "max_attempts": max_attempts,
            "solicitation_id": solicitation_id,
        },
    ).mappings().all()

    return [
        ReviewObservation(
            solicitation_id=row["solicitation_id"],
            issue_key=row["issue_key"],
            issue_type=ReviewIssueType(row["issue_type"]),
            evidence=row["evidence"],
            document_id=row["document_id"],
            document_version_id=row["document_version_id"],
            external_link_id=row["external_link_id"],
        )
        for row in rows
    ]