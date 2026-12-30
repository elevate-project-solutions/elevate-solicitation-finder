from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.collectors.document_acquisition.models import (
    DocumentAccessBlockedError,
    DocumentDownloadError,
    DocumentStorageError,
    DocumentValidationError,
    UnsupportedDocumentError,
)
from app.collectors.document_acquisition.validation import validate_document

# Every query uses the same eligibility filter as the existing collection.
DISCOVERY_SQL = """
    SELECT s.id AS solicitation_id, s.solicitation_number
    FROM solicitations s
    LEFT JOIN solicitation_addendum_checks c ON c.solicitation_id = s.id
    WHERE s.source = 'texas_esbd'
        AND LOWER(TRIM(s.status)) IN ('open', 'unknown')
        AND s.due_at > NOW() + :min_days * INTERVAL '1 day'
        AND NULLIF(TRIM(s.solicitation_number), '') IS NOT NULL
        AND (c.solicitation_id IS NULL OR c.next_check_at <= clock_timestamp())
    ORDER BY c.last_checked_at ASC NULLS FIRST, s.id
    LIMIT :limit
"""

REFRESH_SQL = """
    SELECT sd.id AS document_id, dv.id AS version_id, dv.file_name
    FROM solicitation_documents sd
    JOIN solicitations s ON s.id = sd.solicitation_id
    JOIN LATERAL (
        SELECT id, file_name, source_url, download_status, sha256_hash,
            storage_key
        FROM document_versions
        WHERE document_id = sd.id
        ORDER BY version_number DESC
        LIMIT 1
    ) dv ON TRUE
    LEFT JOIN addendum_document_checks c ON c.document_id = sd.id
    WHERE s.source = 'texas_esbd'
        AND LOWER(TRIM(s.status)) IN ('open', 'unknown')
        AND s.due_at > NOW() + :min_days * INTERVAL '1 day'
        AND sd.source_file_id IS NOT NULL
        AND sd.source_file_id NOT LIKE 'archive:%'
        AND EXISTS (
            SELECT 1
            FROM addendum_documents ad
            WHERE ad.document_id = sd.id
        )
        AND dv.download_status = 'downloaded'
        AND dv.sha256_hash IS NOT NULL
        AND dv.storage_key IS NOT NULL
        AND (
            dv.source_url LIKE 'https://www.txsmartbuy.gov/%'
            OR dv.source_url LIKE 'https://txsmartbuy.gov/%'
        )
        AND (c.document_id IS NULL OR c.next_check_at <= clock_timestamp())
    ORDER BY c.last_checked_at ASC NULLS FIRST, sd.id
    LIMIT :limit
"""

# Table names and column names below come only from these constants.
CHECK_TABLES = {
    "discover": ("solicitation_addendum_checks", "solicitation_id"),
    "refresh": ("addendum_document_checks", "document_id"),
}
SUCCESS = {"success", "unchanged", "changed"}


@dataclass(frozen=True)
class CheckResult:
    status: str
    version_id: int | None = None
    error: str | None = None
    retryable: bool = False


def get_candidates(connection, *, phase, limit, min_days, lock=False):
    if phase == "discover":
        sql = DISCOVERY_SQL
        locking = " FOR UPDATE OF s SKIP LOCKED"
    elif phase == "refresh":
        sql = REFRESH_SQL
        locking = " FOR UPDATE OF sd SKIP LOCKED"
    else:
        raise ValueError("Invalid monitor phase")

    if lock:
        sql += locking

    return connection.execute(
        text(sql),
        {"limit": limit, "min_days": min_days},
    ).mappings().all()


def is_due(connection, *, phase, record_id):
    table, key = CHECK_TABLES[phase]
    row = connection.execute(
        text(f"""
            SELECT next_check_at <= clock_timestamp() AS due
            FROM {table} WHERE {key} = :id
        """),
        {"id": record_id},
    ).mappings().one_or_none()
    # A NULL retry date is a terminal pause, not a due check.
    return row is None or row["due"] is True


def check_schedule(result, previous_failures, *, max_attempts, now):
    if result.status in SUCCESS:
        return 0, now + timedelta(hours=24)
    failures = previous_failures + 1
    if result.retryable and failures < max_attempts:
        hours = min(2 ** (failures - 1), 24)
        return failures, now + timedelta(hours=hours)
    return failures, None


def record_check(connection, *, phase, record_id, result, max_attempts):
    table, key = CHECK_TABLES[phase]
    previous_failures = connection.execute(
        text(f"SELECT failure_count FROM {table} WHERE {key} = :id"),
        {"id": record_id},
    ).scalar_one_or_none() or 0
    now = connection.execute(text("SELECT clock_timestamp()")).scalar_one()
    failures, next_check = check_schedule(
        result, previous_failures, max_attempts=max_attempts, now=now,
    )
    # Only the document check table has a version foreign key.
    version_col = ", last_checked_version_id" if phase == "refresh" else ""
    version_val = ", :version_id" if phase == "refresh" else ""
    version_update = (
        ", last_checked_version_id = EXCLUDED.last_checked_version_id"
        if phase == "refresh" else ""
    )
    values = {
        "id": record_id,
        "status": result.status,
        "now": now,
        "success_at": now if result.status in SUCCESS else None,
        "next_check": next_check,
        "failures": failures,
        "error": result.error,
    }
    if phase == "refresh":
        values["version_id"] = result.version_id

    connection.execute(
        text(f"""
            INSERT INTO {table} (
                {key}, status, last_checked_at, last_success_at,
                next_check_at, failure_count, error_message{version_col}
            )
            VALUES (
                :id, :status, :now, :success_at,
                :next_check, :failures, :error{version_val}
            )
            ON CONFLICT ({key}) DO UPDATE SET
                status = EXCLUDED.status,
                last_checked_at = EXCLUDED.last_checked_at,
                last_success_at = COALESCE(
                    EXCLUDED.last_success_at, {table}.last_success_at
                ),
                next_check_at = EXCLUDED.next_check_at,
                failure_count = EXCLUDED.failure_count,
                error_message = EXCLUDED.error_message
                {version_update}
        """),
        values,
    )


def refresh_document(
    connection,
    *,
    document_id: int,
    downloader,
    storage,
    max_size_bytes: int,
) -> CheckResult | None:
    """Check the latest stored version while preserving all old rows."""
    # Also lock here so other callers (including tests) are protected.
    document = connection.execute(
        text("""
            SELECT sd.id
            FROM solicitation_documents sd
            WHERE sd.id = :id
                AND EXISTS (
                    SELECT 1 FROM addendum_documents ad
                    WHERE ad.document_id = sd.id
                )
            FOR UPDATE OF sd
        """),
        {"id": document_id},
    ).scalar_one_or_none()
    if document is None:
        return None

    latest = connection.execute(
        text("""
            SELECT id, version_number, file_name, source_url,
                sha256_hash, storage_key, download_status
            FROM document_versions
            WHERE document_id = :id
            ORDER BY version_number DESC
            LIMIT 1
            FOR UPDATE
        """),
        {"id": document_id},
    ).mappings().one_or_none()

    if (
        latest is None
        or latest["download_status"] != "downloaded"
        or not latest["sha256_hash"]
        or not latest["storage_key"]
        or not latest["source_url"]
    ):
        # A new pending source revision must be collected normally first.
        return None

    version_id = latest["id"]
    temporary_path = None
    started = datetime.now(UTC)

    try:
        downloaded = downloader.download(latest["source_url"])
        temporary_path = downloaded.temporary_path
        validated = validate_document(
            temporary_path,
            file_name=latest["file_name"],
            max_size_bytes=max_size_bytes,
        )
        stored = storage.store(temporary_path, validated)

        if stored.sha256_hash.lower() == latest["sha256_hash"].lower():
            return CheckResult("unchanged", version_id)

        new_id = connection.execute(
            text("""
                INSERT INTO document_versions (
                    document_id, version_number, file_name, source_url,
                    storage_key, sha256_hash, mime_type, file_size_bytes,
                    retrieved_at, download_status, download_attempt_count,
                    last_download_attempt_at
                )
                VALUES (
                    :document_id, :version_number, :file_name, :source_url,
                    :storage_key, :sha256_hash, :mime_type, :file_size_bytes,
                    clock_timestamp(), 'downloaded', 1, :started
                )
                RETURNING id
            """),
            {
                "document_id": document_id,
                "version_number": latest["version_number"] + 1,
                "file_name": latest["file_name"],
                "source_url": latest["source_url"],
                "storage_key": stored.storage_key,
                "sha256_hash": stored.sha256_hash,
                "mime_type": stored.mime_type,
                "file_size_bytes": stored.file_size_bytes,
                "started": started,
            },
        ).scalar_one()
        return CheckResult("changed", new_id)

    except DocumentAccessBlockedError:
        return CheckResult("blocked", version_id, "Manual intervention required")
    except UnsupportedDocumentError:
        return CheckResult("unsupported", version_id, "Unsupported file format")
    except DocumentValidationError:
        return CheckResult("failed", version_id, "Validation failed")
    except DocumentDownloadError as exc:
        return CheckResult(
            "failed", version_id, "Download failed", retryable=exc.retryable,
        )
    except (DocumentStorageError, OSError):
        return CheckResult(
            "failed", version_id, "Storage failed", retryable=True,
        )
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
