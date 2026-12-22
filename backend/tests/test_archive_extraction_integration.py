import os
import zipfile
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.collectors.archive_extraction.models import (
    MIB,
    ArchiveLimits,
    ArchiveStatus,
)
from app.collectors.archive_extraction.service import (
    ArchiveExtractionService,
)
from app.collectors.document_acquisition.checksum import (
    calculate_sha256,
)
from app.collectors.document_acquisition.models import (
    DocumentFormat,
)
from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)
from app.collectors.document_acquisition.validation import (
    build_validation_result,
)


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("ELEVATE_TEST_ARCHIVES") != "1",
    reason="Requires explicit development database opt-in",
)
def test_archive_extraction_lifecycle(tmp_path):
    from app.db.session import engine

    assert engine.url.database == "elevate_dev"

    storage = DocumentFileStorage(
        tmp_path / "documents"
    )

    service = ArchiveExtractionService(
        engine,
        storage,
        limits=ArchiveLimits(),
        max_archive_bytes=100 * MIB,
        enabled=True,
    )

    archive_path = storage.create_temporary_path()

    pdf_content = b"%PDF-1.7\nSynthetic test\n%%EOF"

    with zipfile.ZipFile(
        archive_path,
        "w",
    ) as archive:
        archive.writestr(
            "Scope.pdf",
            pdf_content,
        )

        archive.writestr(
            "Drawings/ScopeCopy.pdf",
            pdf_content,
        )

        archive.writestr(
            "Unsupported.txt",
            "Synthetic document",
        )

    original = storage.store(
        archive_path,
        build_validation_result(
            DocumentFormat.ZIP
        ),
    )

    test_record_id = f"archive-test-{uuid4()}"

    solicitation_id = None

    try:
        with engine.begin() as connection:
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
                        'Archive Integration Test',
                        'open'
                    )
                    RETURNING id
                """),
                {"record_id": test_record_id},
            ).scalar_one()

            document_id = connection.execute(
                text("""
                    INSERT INTO solicitation_documents (
                        solicitation_id,
                        title,
                        document_type
                    )
                    VALUES (
                        :solicitation_id,
                        'Test ZIP',
                        'other'
                    )
                    RETURNING id
                """),
                {
                    "solicitation_id": solicitation_id,
                }
            ).scalar_one()

            version_id = connection.execute(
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
                        'test.zip',
                        :storage_key,
                        :sha256_hash,
                        'application/zip',
                        :file_size_bytes,
                        'downloaded'
                    )
                    RETURNING id
                """),
                {
                    "document_id": document_id,
                    "storage_key": original.storage_key,
                    "sha256_hash": original.sha256_hash,
                    "file_size_bytes": (
                        original.file_size_bytes
                    ),
                },
            ).scalar_one()

        result = service.extract(version_id)

        assert result is not None
        assert result.status == ArchiveStatus.PARTIAL
        assert result.documents_stored == 2
        assert result.documents_skipped == 1

        assert service.extract(version_id) is None

        with engine.connect() as connection:
            member_count = connection.execute(
                text("""
                    SELECT COUNT(*)
                    FROM document_archive_members
                    WHERE parent_version_id = :version_id
                """),
                {"version_id": version_id},
            ).scalar_one()

            assert member_count == 3

            rows = connection.execute(
                text("""
                    SELECT
                        dv.storage_key,
                        dv.sha256_hash,
                        dv.source_url,
                        dv.download_status,
                        sd.solicitation_id
                        
                    FROM document_archive_members m
                    
                    JOIN document_versions dv
                        ON dv.id = m.child_version_id
                        
                    JOIN solicitation_documents sd
                        ON sd.id = dv.document_id
                        
                    WHERE m.parent_version_id = :version_id
                    ORDER BY m.member_path
                """),
                {"version_id": version_id},
            ).mappings().all()

            assert len(rows) == 2

            # Identical bytes share one physical object
            assert rows[0]["storage_key"] == (
                rows[1]["storage_key"]
            )

            for row in rows:
                assert row["solicitation_id"] == solicitation_id
                assert row["download_status"] == "downloaded"
                assert row["source_url"] is None

                path = storage.get_path(
                    row["storage_key"]
                )

                assert path.read_bytes() == pdf_content

                assert calculate_sha256(path) == (
                    row["sha256_hash"]
                )

        assert calculate_sha256(
            storage.get_path(original.storage_key)
        ) == original.sha256_hash

    finally:
        if solicitation_id is not None:
            with engine.begin() as connection:
                connection.execute(
                    text("""
                        DELETE FROM solicitations
                        WHERE id = :solicitation_id
                            AND source_record_id = :record_id
                    """),
                    {
                        "solicitation_id": solicitation_id,
                        "record_id": test_record_id,
                    },
                )