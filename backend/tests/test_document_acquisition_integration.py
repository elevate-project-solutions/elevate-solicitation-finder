from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.collectors.document_acquisition.models import (
    DownloadedDocument,
    DownloadStatus,
)
from app.collectors.document_acquisition.service import (
    DocumentAcquisitionService,
)
from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)
from app.db.session import engine


@pytest.mark.integration
def test_document_acquisition_lifecycle(
    tmp_path,
):
    document_id = None

    storage = DocumentFileStorage(
        tmp_path / "documents"
    )

    downloader = MagicMock()

    service = DocumentAcquisitionService(
        engine,
        downloader,
        storage,
        enabled=True,
        max_size_bytes=1024 * 1024,
    )

    content = (
        b"%PDF-1.7\n"
        b"Synthetic integration document\n"
        b"%%EOF"
    )

    try:
        with engine.begin() as connection:
            solicitation_id = connection.execute(
                text(
                    """
                    SELECT id
                    FROM solicitations
                    ORDER BY id
                    LIMIT 1
                    """
                )
            ).scalar_one_or_none()

            if solicitation_id is None:
                pytest.skip(
                    "No development solicitation available"
                )

            document_id = connection.execute(
                text(
                    """
                    INSERT INTO solicitation_documents (
                        solicitation_id,
                        title,
                        document_type,
                        source_file_id
                    )
                    VALUES (
                        :solicitation_id,
                        'Integration Test Document',
                        'other',
                        :source_file_id
                    )
                    RETURNING id
                    """
                ),
                {
                    "solicitation_id": solicitation_id,
                    "source_file_id": (
                        f"integration-{uuid4()}"
                    ),
                },
            ).scalar_one()

            version_id = connection.execute(
                text(
                    """
                    INSERT INTO document_versions (
                        document_id,
                        version_number,
                        file_name,
                        source_url
                    )
                    VALUES (
                        :document_id,
                        1,
                        'integration.pdf',
                        :source_url
                    )
                    RETURNING id
                    """
                ),
                {
                    "document_id": document_id,
                    "source_url": (
                        "https://www.txsmartbuy.gov/"
                        "synthetic-integration.pdf"
                    ),
                },
            ).scalar_one()

        path = storage.create_temporary_path()

        path.write_bytes(content)

        downloader.download.return_value = (
            DownloadedDocument(
                temporary_path=path,
                file_size_bytes=len(content),
            )
        )

        result = service.acquire(version_id)

        assert result.status == (
            DownloadStatus.DOWNLOADED
        )

        with engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT *
                    FROM document_versions
                    WHERE id = :version_id
                    """
                ),
                {"version_id": version_id},
            ).mappings().one()

        assert row["download_status"] == "downloaded"

        assert row["download_attempt_count"] == 1

        assert row["mime_type"] == "application/pdf"

        assert row["file_size_bytes"] == len(content)

        assert len(row["sha256_hash"]) == 64

        assert row["storage_key"] == result.storage_key

        stored_path = storage.get_path(
            row["storage_key"]
        )

        assert stored_path.read_bytes() == content

        # Completed versions must not download again.
        assert service.acquire(version_id) is None

        downloader.download.assert_called_once()

    finally:
        if document_id is not None:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        DELETE FROM solicitation_documents
                        WHERE id = :document_id
                          AND title =
                              'Integration Test Document'
                        """
                    ),
                    {"document_id": document_id},
                )