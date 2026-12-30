import hashlib
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.collectors.document_acquisition.models import (
    DocumentFormat,
)
from app.collectors.document_acquisition.repository import (
    save_downloaded_document,
)
from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)
from app.collectors.document_acquisition.validation import (
    build_validation_result,
)
from app.collectors.esbd_attachment_storage import (
    save_esbd_attachments,
)


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("ELEVATE_TEST_PROVENANCE") != "1",
    reason="Requires explicit development database opt in",
)
def test_document_version_provenance(tmp_path):
    from app.db.session import engine

    assert engine.url.database == "elevate_dev"

    storage = DocumentFileStorage(
        tmp_path / "document"
    )

    original_content = b"%PDF-1.7\nOriginal content\n%%EOF"
    revised_content = b"%PDF-1.7\nRevised content\n%%EOF"

    def store_content(content):
        path = storage.create_temporary_path()
        path.write_bytes(content)

        return storage.store(
            path,
            build_validation_result(DocumentFormat.PDF),
        )

    original = store_content(original_content)
    revised = store_content(revised_content)

    record_id = f"provenance-test-{uuid4()}"

    attachement = SimpleNamespace(
        file_id="test-attachment-1",
        title="Technical Specifications",
        filename="specifications.pdf",
        url="https://example.invalid/specifications.pdf",
    )

    with engine.connect() as connection:
        transaction = connection.begin()

        try:
            solicitation_id = connection.execute(
                text("""
                    INSERT INTO solicitations (
                        source,
                        source_record_id,
                        title,
                        status
                    )
                    VALUES (
                        'texas_esbd',
                        :record_id,
                        'Document Provenance Test',
                        'open'
                    )
                    RETURNING id
                """),
                {"record_id": record_id},
            ).scalar_one()

            raw_connection = (
                connection.connection.dbapi_connection
            )

            def get_versions():
                return connection.execute(
                    text("""
                        SELECT dv.*
                        FROM document_versions dv
                        JOIN solicitation_documents sd
                            ON sd.id = dv.document_id
                        WHERE sd.solicitation_id = :id
                        ORDER BY dv.version_number
                    """),
                    {"id": solicitation_id},
                ).mappings().all()

            # Discover the original attachment
            result = save_esbd_attachments(
                raw_connection,
                solicitation_id,
                [attachement],
            )

            assert result.created == 1

            versions = get_versions()

            assert len(versions) == 1
            assert versions[0]["version_number"] == 1
            assert versions[0]["download_status"] == "pending"

            original_id = versions[0]["id"]
            original_url = attachement.url

            # Confirm the original acquisition
            before = connection.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            save_downloaded_document(
                connection,
                version_id=original_id,
                document=original,
            )

            first_version = get_versions()[0]

            assert first_version["download_status"] == "downloaded"
            assert first_version["source_url"] == original_url
            assert first_version["retrieved_at"] >= before
            assert first_version["sha256_hash"] == (
                hashlib.sha256(original_content).hexdigest()
            )

            # Rediscover the same attachment
            save_esbd_attachments(
                raw_connection,
                solicitation_id,
                [attachement],
            )

            versions = get_versions()

            assert len(versions) == 1
            assert versions[0] == first_version

            # Discover a revised source URL
            attachement.url = (
                "https://example.invalid/specifications-v2.pdf"
            )

            save_esbd_attachments(
                raw_connection,
                solicitation_id,
                [attachement],
            )

            versions = get_versions()

            assert len(versions) == 2
            assert versions[0] == first_version
            assert versions[1]["version_number"] == 2
            assert versions[1]["download_status"] == "pending"

            revised_id = versions[1]["id"]

            # Confirm the revised acquisition
            save_downloaded_document(
                connection,
                version_id=revised_id,
                document=revised,
            )

            versions = get_versions()

            assert versions[0] == first_version
            assert versions[1]["download_status"] == "downloaded"
            assert versions[1]["source_url"] == attachement.url
            assert versions[1]["sha256_hash"] == (
                hashlib.sha256(revised_content).hexdigest()
            )

            assert versions[0]["sha256_hash"] != (
                versions[1]["sha256_hash"]
            )

            assert versions[0]["storage_key"] != (
                versions[1]["storage_key"]
            )

            # Repeated discovery must not create version 3
            save_esbd_attachments(
                raw_connection,
                solicitation_id,
                [attachement],
            )

            assert len(get_versions()) == 2

            # Attempt to overwrite the original version
            with pytest.raises(
                RuntimeError,
                match="already stored",
            ):
                save_downloaded_document(
                    connection,
                    version_id=original_id,
                    document=revised,
                )

            assert get_versions()[0] == first_version

        finally:
            transaction.rollback()