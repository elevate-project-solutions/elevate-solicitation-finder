import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import text

from app.collectors.archive_extraction.models import (
    ArchiveCandidate,
    ArchiveStatus,
    PreparedMember,
)
from app.collectors.document_acquisition.models import (
    StoredDocument,
)

def get_pending_archives(
    connection,
    *,
    limit: int,
    max_attempts: int,
    min_days_until_deadline: int,
    version_id: int | None = None,
) -> list[ArchiveCandidate]:
    rows = connection.execute(
        text("""
            SELECT
                dv.id AS version_id,
                dv.document_id,
                sd.solicitation_id,
                dv.file_name,
                dv.storage_key,
                dv.sha256_hash,
                dv.file_size_bytes,
                COALESCE(a.attempt_count, 0)
                    AS attempt_count
                    
            FROM document_versions dv
            
            JOIN solicitation_documents sd
                ON sd.id = dv.document_id
            
            LEFT JOIN document_archive_extractions a
                ON a.parent_version_id = dv.id
                
            WHERE dv.download_status = 'downloaded'
                AND dv.mime_type = 'application/zip'
                AND dv.storage_key IS NOT NULL
                AND dv.sha256_hash IS NOT NULL
                
                AND dv.id = COALESCE(
                    CAST(:version_id AS BIGINT),
                    dv.id
                )
                
                AND (
                    a.parent_version_id IS NULL
                    
                    OR (
                        a.status = 'failed'
                        AND a.attempt_count < :max_attempts
                        AND a.next_retry_at <= NOW()
                    )
                )
            AND (
                NTO :archives_only
                OR LOWER(dv.file_name) LIKE '%.zip'
            )
                
            ORDER BY dv.id
            LIMIT :limit
        """),
        {
            "version_id": version_id,
            "limit": limit,
            "max_attempts": max_attempts,
            "archives_only": archives_only,
        },
    ).mappings().all()

    return [
        ArchiveCandidate(**dict(row))
        for row in rows
    ]

def lock_archive(
    connection,
    *,
    version_id: int,
    max_attempts: int,
) -> ArchiveCandidate | None:
    locked = connection.execute(
        text("""
            SELECT id
            FROM document_versions
            WHERE id = :version_id
            FOR UPDATE SKIP LOCKED
        """),
        {"version_id": version_id},
    ).scalar_one_or_none()

    if locked is None:
        return None

    candidates = get_pending_archives(
        connection,
        limit=1,
        version_id=version_id,
        max_attempts=max_attempts,
    )

    return candidates[0] if candidates else None

def save_archive_outcome(
    connection,
    *,
    candidate: ArchiveCandidate,
    status: ArchiveStatus,
    max_attempts: int,
    error_message: str | None = None,
) -> None:
    attempt_count = candidate.attempt_count + 1

    next_retry_at = None

    if (
        status == ArchiveStatus.FAILED
        and attempt_count < max_attempts
    ):
        delay_hours = 2 ** (attempt_count - 1)

        next_retry_at = (
            datetime.now(UTC)
            + timedelta(hours=min(delay_hours, 24))
        )

    connection.execute(
        text("""
            INSERT INTO document_archive_extractions (
                parent_version_id,
                status,
                attempt_count,
                checked_at,
                next_retry_at,
                error_message
            )
            VALUES (
                :parent_version_id,
                :status,
                :attempt_count,
                NOW(),
                :next_retry_at,
                :error_message
            )
            ON CONFLICT (parent_version_id)
            DO UPDATE SET
                status = EXCLUDED.status,
                attempt_count = EXCLUDED.attempt_count,
                checked_at = NOW(),
                next_retry_at = EXCLUDED.next_retry_at,
                error_message = EXCLUDED.error_message
        """),
        {
            "parent_version_id": candidate.version_id,
            "status": status.value,
            "attempt_count": attempt_count,
            "next_retry_at": next_retry_at,
            "error_message": error_message,
        },
    )

def save_child_document(
    connection,
    *,
    candidate: ArchiveCandidate,
    member: PreparedMember,
    stored: StoredDocument,
) -> int:
    """Creates a document version for an extracted member"""

    file_name = Path(member.member_path).name

    path_hash = hashlib.sha256(
        member.member_path.encode("utf-8")
    ).hexdigest()

    source_file_id = (
        f"archive:{candidate.version_id}:{path_hash}"
    )

    document_id = connection.execute(
        text("""
            INSERT INTO solicitation_documents (
                solicitation_id,
                title,
                document_type,
                source_file_id
            )
            VALUES (
                :solicitation_id,
                :title,
                'other',
                :source_file_id
            )
            RETURNING id
        """),
        {
            "solicitation_id": candidate.solicitation_id,
            "title": file_name,
            "source_file_id": source_file_id,
        },
    ).scalar_one()

    child_version_id = connection.execute(
        text("""
            INSERT INTO document_versions (
                document_id,
                version_number,
                file_name,
                storage_key,
                sha256_hash,
                mime_type,
                file_size_bytes,
                download_status
            )
            VALUES (
                :document_id,
                1,
                :file_name,
                :storage_key,
                :sha256_hash,
                :mime_type,
                :file_size_bytes,
                'downloaded'
            )
            RETURNING id
        """),
        {
            "document_id": document_id,
            "file_name": file_name,
            "storage_key": stored.storage_key,
            "sha256_hash": stored.sha256_hash,
            "mime_type": stored.mime_type,
            "file_size_bytes": stored.file_size_bytes,
        },
    ).scalar_one()

    # Preserve explicitly known addendum associations
    connection.execute(
        text("""
            INSERT INTO addendum_documents (
                addendum_id,
                document_id
            )
            SELECT
                addendum_id,
                :child_document_id
            FROM addendum_documents
            WHERE document_id = :parent_document_id
            ON CONFLICT DO NOTHING
        """),
        {
            "child_document_id": document_id,
            "parent_document_id": candidate.document_id,
        },
    )

    return child_version_id

def save_archive_member(
    connection,
    *,
    candidate: ArchiveCandidate,
    member: PreparedMember,
    child_version_id: int | None,
) -> None:
    connection.execute(
        text("""
            INSERT INTO document_archive_members (
                parent_version_id,
                member_path,
                member_status,
                uncompressed_size,
                child_version_id,
                error_message
            )
            VALUES (
                :parent_version_id,
                :member_path,
                :member_status,
                :uncompressed_size,
                :child_version_id,
                :error_message
            )
        """),
        {
            "parent_version_id": candidate.version_id,
            "member_path": member.member_path,
            "member_status": member.status.value,
            "uncompressed_size": member.file_size_bytes,
            "child_version_id": child_version_id,
            "error_message": member.error_message,
        },
    )