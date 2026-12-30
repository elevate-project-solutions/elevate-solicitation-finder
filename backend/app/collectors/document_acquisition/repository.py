from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.collectors.document_acquisition.models import (
    DocumentCandidate,
    DownloadStatus,
    StoredDocument,
)


def get_pending_documents(
    connection,
    *,
    limit: int,
    max_attempts: int,
    min_days_until_deadline: int,
    archives_only: bool = False,
) -> list[DocumentCandidate]:
    rows = connection.execute(
        text("""
            SELECT
                dv.id AS version_id,
                dv.document_id,
                sd.solicitation_id,
                dv.file_name,
                dv.source_url
            FROM document_versions dv
            JOIN solicitation_documents sd
                ON sd.id = dv.document_id
            JOIN solicitations s
                ON s.id = sd.solicitation_id
            WHERE dv.source_url IS NOT NULL
                AND dv.storage_key IS NULL
                AND dv.sha256_hash IS NULL
                AND dv.download_attempt_count
                    < :max_attempts
                AND (
                    dv.download_status = 'pending'
                    OR (
                        dv.download_status = 'failed'
                        AND dv.download_retryable = TRUE
                        AND dv.next_download_attempt_at
                            <=NOW()
                    )
                )
                AND LOWER(TRIM(s.status))
                    IN ('open', 'unknown')
                AND s.due_at > (
                    NOW()
                    + :min_days * INTERVAL '1 day'
                )
                AND (
                    dv.source_url LIKE
                        'https://txsmartbuy.gov/%'
                    OR dv.source_url LIKE
                        'https://www.txsmartbuy.gov/%'
                )

                AND (
                    NOT :archives_only
                    OR LOWER(dv.file_name) LIKE '%.zip'
                )

            ORDER BY s.due_at, dv.id
            LIMIT :limit
        """),
        {
            "limit": limit,
            "max_attempts": max_attempts,
            "min_days": min_days_until_deadline,
            "archives_only": archives_only,
        },
    ).mappings().all()

    return [
        DocumentCandidate(**dict(row)) 
        for row in rows
    ]


def lock_candidate(
    connection,
    *,
    version_id: int,
    max_attempts: int,
) -> DocumentCandidate | None:
    row = (
        connection.execute(
            text(
                """
            SELECT
                dv.id AS version_id,
                dv.document_id,
                sd.solicitation_id,
                dv.file_name,
                dv.source_url
            FROM document_versions dv
            JOIN solicitation_documents sd
                ON sd.id = dv.document_id
            WHERE dv.id = :version_id
                AND dv.source_url IS NOT NULL
                AND dv.storage_key IS NULL
                AND dv.sha256_hash IS NULL
                AND dv.download_attempt_count
                    < :max_attempts
                AND (
                    dv.download_status = 'pending'
                    OR (
                        dv.download_status = 'failed'
                        AND dv.download_retryable = TRUE
                        AND dv.next_download_attempt_at
                            <= NOW()
                    )
                )
            FOR UPDATe OF dv SKIP LOCKED
            """
            ),
            {
                "version_id": version_id,
                "max_attempts": max_attempts,
            },
        )
        .mappings()
        .one_or_none()
    )

    if row is None:
        return None

    return DocumentCandidate(**dict(row))


def record_attempt(
    connection,
    *,
    version_id: int,
) -> int:
    return connection.execute(
        text(
            """
            UPDATE document_versions
            SET
                download_attempt_count =
                    download_attempt_count + 1,
                last_download_attempt_at = NOW()
            WHERE id = :version_id
            RETURNING download_attempt_count
            """
        ),
        {"version_id": version_id},
    ).scalar_one()


def save_downloaded_document(
    connection,
    *,
    version_id: int,
    document: StoredDocument,
) -> None:
    result = connection.execute(
        text(
            """
            UPDATE document_versions
            SET
                storage_key = :storage_key,
                sha256_hash = :sha256_hash,
                mime_type = :mime_type,
                file_size_bytes = :file_size,
                retrieved_at = clock_timestamp(),
                download_status = 'downloaded',
                download_error = NULL,
                download_retryable = FALSE,
                next_download_attempt_at = NULL
            WHERE id = :version_id
                AND download_status <> 'downloaded'
                AND storage_key IS NULL
                AND sha256_hash IS NULL
            """
        ),
        {
            "version_id": version_id,
            "storage_key": document.storage_key,
            "sha256_hash": document.sha256_hash,
            "mime_type": document.mime_type,
            "file_size": document.file_size_bytes,
        },
    )

    if result.rowcount != 1:
        raise.RuntimeError(
            "Document version is missing or already stored"
        )


def save_download_failure(
    connection,
    *,
    version_id: int,
    status: DownloadStatus,
    error_message: str,
    retryable: bool,
    attempt_count: int,
    max_attempts: int,
) -> None:
    can_retry = (
        retryable and attempt_count < max_attempts and status == DownloadStatus.FAILED
    )

    next_attempt = None

    if can_retry:
        delay_minutes = min(
            60 * (2 ** (attempt_count - 1)),
            1440,
        )

        next_attempt = datetime.now(UTC) + timedelta(minutes=delay_minutes)

    connection.execute(
        text(
            """
            UPDATE document_versions
            SET
                download_status = :status,
                download_error = :error_message,
                download_retryable = :retryable,
                next_download_attempt_at =
                    :next_attempt
            WHERE id = :version_id
            """
        ),
        {
            "version_id": version_id,
            "status": status.value,
            "error_message": error_message[:500],
            "retryable": can_retry,
            "next_attempt": next_attempt,
        },
    )
