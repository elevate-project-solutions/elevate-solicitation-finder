from dataclasses import dataclass

from app.collectors.esbd_attachments import ESBDAttachment


@dataclass(frozen=True)
class SaveResult:
    created: int
    updated: int


def save_esbd_attachments(
    connection,
    solicitation_id: int,
    attachments: list[ESBDAttachment],
) -> SaveResult:
    created = 0
    updated = 0

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT id
            FROM solicitations
            WHERE id = %s
            FOR UPDATE
            """,
            (solicitation_id,),
        )

        if cursor.fetchone() is None:
            raise ValueError("Solicitation does not exist")

        for attachment in attachments:
            cursor.execute(
                """
                SELECT id
                FROM solicitation_documents
                WHERE solicitation_id = %s
                    AND source_file_id = %s
                """,
                (solicitation_id, attachment.file_id),
            )

            existing = cursor.fetchone()
            next_version = 1

            if existing:
                document_id = existing[0]

                cursor.execute(
                    """
                    UPDATE solicitation_documents
                    SET title = %s
                    WHERE id = %s
                    """,
                    (attachment.title, document_id),
                )

                cursor.execute(
                    """
                    SELECT
                        id,
                        version_number,
                        source_url,
                        download_status,
                        storage_key,
                        sha256_hash,
                    FROM document_versions
                    WHERE document_id = %s
                    ORDER BY version_number DESC
                    LIMIT 1
                    FOR UPDATE
                    """,
                    (document_id,),
                )

                latest = cursor.fetchone()
                updated += 1

                if latest is not None:
                    (
                        version_id,
                        version_number,
                        source_url,
                        download_status,
                        storage_key,
                        sha256_hash,
                    ) = latest

                    has_stored_content = (
                        download_status == "downloaded"
                        or storage_key is not None
                        or sha256_hash is not None
                    )

                    if has_stored_content:
                        if source_url == attachment.url:
                            continue

                        next_version = version_number + 1

                    else:
                        cursor.execute(
                            """
                            UPDATE document_versions
                            SET
                                file_name = %s,
                                source_url = %s
                            WHERE id = %s
                            """,
                            (
                                attachment.filename,
                                attachment.url,
                                version_id,
                            ),
                        )

                        continue

            else:
                cursor.execute(
                    """
                    INSERT INTO solicitation_documents (
                        solicitation_id,
                        title,
                        document_type,
                        source_file_id
                    )
                    VALUES (%s, %s, 'other', %s)
                    RETURNING id
                    """,
                    (
                        solicitation_id,
                        attachment.title,
                        attachment.file_id,
                    ),
                )

                document_id = cursor.fetchone()[0]
                created += 1

            cursor.execute(
                """
                INSERT INTO document_versions (
                    document_id,
                    version_number,
                    file_name,
                    source_url
                )
                VALUES (%s, %s, %s, %s)
                """,
                (
                    document_id,
                    next_version,
                    attachment.filename,
                    attachment.url,
                ),
            )

    return SaveResult(
        created=created,
        updated=updated,
    )