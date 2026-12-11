from unittest.mock import MagicMock, patch

import pytest

from app.collectors.document_acquisition.models import (
    DocumentCandidate,
    DocumentDownloadError,
    DownloadedDocument,
    DownloadStatus,
)
from app.collectors.document_acquisition.service import (
    DocumentAcquisitionService,
)
from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)


MODULE = (
    "app.collectors.document_acquisition.service"
)


@pytest.fixture
def service(tmp_path):
    storage = DocumentFileStorage(
        tmp_path / "documents"
    )

    return DocumentAcquisitionService(
        MagicMock(),
        MagicMock(),
        storage,
        enabled=True,
        max_size_bytes=1024 * 1024,
    )


def test_disabled_acquisition(service):
    service.enabled = False

    with pytest.raises(
        DocumentDownloadError
    ):
        service.acquire(1)

    service.engine.begin.assert_not_called()


def test_skips_unavailable_candidate(service):
    with patch(
        f"{MODULE}.lock_candidate",
        return_value=None,
    ):
        assert service.acquire(1) is None

    service.downloader.download.assert_not_called()


def test_successful_acquisition(service):
    candidate = DocumentCandidate(
        version_id=1,
        document_id=1,
        solicitation_id=1,
        file_name="test.pdf",
        source_url=(
            "https://www.txsmartbuy.gov/test.pdf"
        ),
    )

    path = service.storage.create_temporary_path()

    content = b"%PDF-1.7 test"

    path.write_bytes(content)

    service.downloader.download.return_value = (
        DownloadedDocument(
            temporary_path=path,
            file_size_bytes=len(content),
        )
    )

    with (
        patch(
            f"{MODULE}.lock_candidate",
            return_value=candidate,
        ),
        patch(
            f"{MODULE}.record_attempt",
            return_value=1,
        ),
        patch(
            f"{MODULE}.save_downloaded_document"
        ) as save_document,
    ):
        result = service.acquire(1)

    assert result.status == (
        DownloadStatus.DOWNLOADED
    )

    assert result.storage_key is not None

    save_document.assert_called_once()

    assert not path.exists()


def test_retryable_failure(service):
    candidate = DocumentCandidate(
        version_id=1,
        document_id=1,
        solicitation_id=1,
        file_name="test.pdf",
        source_url=(
            "https://www.txsmartbuy.gov/test.pdf"
        ),
    )

    service.downloader.download.side_effect = (
        DocumentDownloadError(
            "Temporary HTTP failure",
            retryable=True,
        )
    )

    with (
        patch(
            f"{MODULE}.lock_candidate",
            return_value=candidate,
        ),
        patch(
            f"{MODULE}.record_attempt",
            return_value=1,
        ),
        patch(
            f"{MODULE}.save_download_failure"
        ) as save_failure,
    ):
        result = service.acquire(1)

    assert result.status == DownloadStatus.FAILED

    assert (
        save_failure.call_args.kwargs["retryable"]
        is True
    )