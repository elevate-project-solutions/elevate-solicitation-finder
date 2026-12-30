from sqlalchemy import text

from app.collectors.object_storage.models import (
    ObjectCandidate,
)


def get_pending_objects(
    connection,
    *,
    bucket: str,
    limit: int,
    max_attempts: int,
) -> list[ObjectCandidate]:
    rows = connection.execute(
        text("""
            WITH candidates AS (
                SELECT DISTINCT ON (dv.storage_key)
                    dv.storage_key,
                    LOWER(dv.sha256_hash) AS sha256_hash,
                    dv.file_size_bytes,
                    dv.mime_type
                    
                FROM document_versions dv
                
                WHERE dv.download_status = 'downloaded'
                    AND dv.storage_key IS NOT NULL
                    AND dv.sha256_hash IS NOT NULL
                    AND dv.mime_type IS NOT NULL
                    AND dv.file_size_bytes > 0
                    AND (
                        dv.source_url LIKE
                            'https://txsmartbuy.gov/%'
                        OR dv.source_url LIKE
                            'https://www.txsmartbuy.gov/%'
                    )
                    
                ORDER BY dv.storage_key, dv.id
            )
            
            SELECT
                c.storage_key,
                c.sha256_hash,
                c.file_size_bytes,
                c.mime_type
                
            FROM candidates c
            
            LEFT JOIN document_object_copies o
                ON o.storage_key = c.storage_key
                AND o.bucket = :bucket
                
            WHERE o.storage_key IS NULL
                OR (
                    o.status = 'failed'
                    AND o.attempt_count < :max_attempts
                    AND o.next_retry_at <= NOW()
                )
                
            ORDER BY c.storage_key
            
            LIMIT :limit
        """),
        {
            "bucket": bucket,
            "limit": limit,
            "max_attempts": max_attempts,
        },
    ).mappings().all()

    return [
        ObjectCandidate(**row)
        for row in rows
    ]

def record_object_result(
    connection,
    *,
    bucket: str,
    candidate: ObjectCandidate,
    status: str,
    remote_version_id: str | None = None,
    error_message: str | None = None,
) -> None:
    connection.execute(
        text("""
            INSERT INTO document_object_copies (
                bucket,
                storage_key,
                sha256_hash,
                file_size_bytes,
                mime_type,
                status,
                remote_version_id,
                attempt_count,
                checked_at,
                next_retry_at,
                error_message
            )
            VALUES (
                :bucket,
                :storage_key,
                :sha256_hash,
                :file_size_bytes,
                :mime_type,
                :status,
                :remote_version_id,
                1,
                NOW(),
                CASE
                    WHEN :status = 'failed'
                    THEN NOW() + INTERVAL '1 hour'
                    ELSE NULL
                END,
                :error_message
            )
            
            ON CONFLICT (bucket, storage_key)
            DO UPDATE SET
                status = EXCLUDED.status,
                remote_version_id =
                    EXCLUDED.remote_version_id,
                attempt_count =
                    document_object_copies.attempt_count + 1,
                checked_at = NOW(),
                next_retry_at = EXCLUDED.next_retry_at,
                error_message = EXCLUDED.error_message
                
            WHERE document_object_copies.status <> 'verified'
        """),
        {
            "bucket": bucket,
            "storage_key": candidate.storage_key,
            "sha256_hash": candidate.sha256_hash,
            "file_size_bytes": candidate.file_size_bytes,
            "mime_type": candidate.mime_type,
            "status": status,
            "remote_version_id": remote_version_id,
            "error_message": error_message,
        },
    )