import hashlib
import os
from dataclasses import replace
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.collectors.addenda.monitor import (
    is_due,
    record_check,
    refresh_document,
)
from app.collectors.document_acquisition.models import (
    DocumentAccessBlockedError,
    DocumentFormat,
    DownloadedDocument,
)
from app.collectors.document_acquisition.repository import save_downloaded_document
from app.collectors.document_acquisition.storage import DocumentFileStorage
from app.collectors.document_acquisition.validation import build_validation_result
from app.collectors.esbd_attachment_storage import save_esbd_attachments
from app.collectors.esbd_attachments import ESBDAttachment


class FakeDownloader:
    def __init__(self, storage, content, *, blocked=False):
        self.storage = storage
        self.content = content
        self.blocked = blocked

    def download(self, url):
        assert url == "https://example.invalid/addendum.pdf"
        if self.blocked:
            raise DocumentAccessBlockedError("Synthetic restriction")
        path = self.storage.create_temporary_path()
        path.write_bytes(self.content)
        return DownloadedDocument(path, len(self.content))


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("ELEVATE_TEST_ADDENDA") != "1",
    reason="Requires explicit development database opt-in",
)
def test_addendum_detection_and_refresh(tmp_path):
    from app.db.session import engine

    assert engine.url.database == "elevate_dev"
    storage = DocumentFileStorage(tmp_path / "documents")
    original = b"%PDF-1.7\noriginal addendum\n%%EOF"
    revised = b"%PDF-1.7\nrevised addendum\n%%EOF"
    attachment = ESBDAttachment(
        file_id="test-addendum",
        title="Addendum No. 1",
        filename="addendum.pdf",
        url="https://example.invalid/addendum.pdf",
        solicitation_number="synthetic",
    )
    supporting = replace(
        attachment,
        file_id="test-exhibit",
        title="Exhibit C Pricing Sheet Per Addendum NO. 1",
    )
    acknowledgment = replace(
        attachment,
        file_id="test-form",
        title="Solicitation Addendum Acknowledgement",
    )
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            solicitation_id = connection.execute(
                text("""
                    INSERT INTO solicitations (
                        source, source_record_id, title, status
                    )
                    VALUES (
                        'texas_esbd', :record_id, 'Synthetic addendum test', 'open'
                    )
                    RETURNING id
                """),
                {"record_id": f"addendum-test-{uuid4()}"},
            ).scalar_one()
            raw = connection.connection.dbapi_connection

            def discover(items):
                return save_esbd_attachments(raw, solicitation_id, items)

            result = discover([attachment, supporting, acknowledgment])
            assert result.addenda_created == 1
            assert result.addendum_documents_linked == 2

            result = discover([attachment, supporting, acknowledgment])
            assert result.addenda_created == 0
            assert result.addendum_documents_linked == 0

            result = discover([
                replace(attachment, file_id="test-addendum-2", title="Addendum 2")
            ])
            assert result.addenda_created == 1
            assert result.addendum_documents_linked == 1

            # The same attachment ID acquiring a conflicting number is flagged.
            result = discover([replace(attachment, title="Addendum 3")])
            assert result.addendum_conflicts == 1
            assert result.addenda_created == 0
            discover([attachment])

            assert connection.execute(
                text("""
                    SELECT COUNT(*) FROM solicitation_addenda
                    WHERE solicitation_id = :id
                """),
                {"id": solicitation_id},
            ).scalar_one() == 2

            assert connection.execute(
                text("""
                    SELECT COUNT(*)
                    FROM addendum_documents ad
                    JOIN solicitation_addenda a ON a.id = ad.addendum_id
                    WHERE a.solicitation_id = :id
                """),
                {"id": solicitation_id},
            ).scalar_one() == 3

            document_id = connection.execute(
                text("""
                    SELECT id FROM solicitation_documents
                    WHERE solicitation_id = :id
                        AND source_file_id = 'test-addendum'
                        AND document_type = 'addendum'
                """),
                {"id": solicitation_id},
            ).scalar_one()

            def versions():
                return connection.execute(
                    text("""
                        SELECT * FROM document_versions
                        WHERE document_id = :id ORDER BY version_number
                    """),
                    {"id": document_id},
                ).mappings().all()

            path = storage.create_temporary_path()
            path.write_bytes(original)
            stored = storage.store(
                path, build_validation_result(DocumentFormat.PDF),
            )
            save_downloaded_document(
                connection, version_id=versions()[0]["id"], document=stored,
            )
            first_version = versions()[0]

            def refresh(content, **kwargs):
                result = refresh_document(
                    connection,
                    document_id=document_id,
                    downloader=FakeDownloader(storage, content, **kwargs),
                    storage=storage,
                    max_size_bytes=1024 * 1024,
                )
                assert result is not None
                record_check(
                    connection,
                    phase="refresh",
                    record_id=document_id,
                    result=result,
                    max_attempts=3,
                )
                return result

            assert is_due(connection, phase="refresh", record_id=document_id)
            assert refresh(original).status == "unchanged"
            assert len(versions()) == 1
            assert versions()[0] == first_version
            assert not is_due(connection, phase="refresh", record_id=document_id)

            assert refresh(revised).status == "changed"
            current = versions()
            assert len(current) == 2
            assert current[0] == first_version
            assert current[1]["source_url"] == first_version["source_url"]
            assert current[1]["version_number"] == 2
            assert current[1]["sha256_hash"] == hashlib.sha256(revised).hexdigest()
            assert storage.get_path(first_version["storage_key"]).read_bytes() == (
                original
            )
            assert refresh(revised).status == "unchanged"
            assert len(versions()) == 2

            assert refresh(revised, blocked=True).status == "blocked"
            assert versions() == current
            check = connection.execute(
                text("""
                    SELECT status, failure_count, next_check_at, last_success_at
                    FROM addendum_document_checks WHERE document_id = :id
                """),
                {"id": document_id},
            ).mappings().one()
            assert check["status"] == "blocked"
            assert check["failure_count"] == 1
            assert check["next_check_at"] is None
            assert check["last_success_at"] is not None

        finally:
            transaction.rollback()
