from unittest.mock import MagicMock, patch

import pytest

from app.collectors.document_acquisition.downloader import (
    ESBD_DOWNLOAD_HOSTS,
    DocumentDownloader,
)
from app.collectors.document_acquisition.models import (
    DocumentAccessBlockedError,
    DocumentDownloadError,
    DocumentTooLargeError,
)
from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)

MODULE = (
    "app.collectors.document_acquisition.downloader"
)

URL = (
    "https://www.txsmartbuy.gov/test.pdf"
)

@pytest.fixture
def downloader(tmp_path):
    return DocumentDownloader(
        DocumentFileStorage(
            tmp_path / "documents"
        ),
        max_size_bytes=1024,
        timeout_seconds=30,
        intervention_manager=MagicMock(),
        allowed_hosts=ESBD_DOWNLOAD_HOSTS,
    )

def make_response(
    *,
    status=200,
    content_type="application/pdf",
    chunks=None,
    headers=None,
):
    response = MagicMock()

    response.status_code = status

    response.headers = {
        "Content_Type": content_type,
        **(headers or {}),
    }

    response.iter_content.return_value = iter(
        chunks or []
    )

    response.__enter__.return_value = response

    return response

def configure_session(mock_session, response):
    session = (
        mock_session.return_value
        .__enter__.return_value
    )

    session.get.return_value = response

    return session

def test_download_pdf(downloader):
    content = b"%PDF-1.7 test"

    response = make_response(
        chunks=[content],
    )

    with (
        patch(
            f"{MODULE}.validate_public_url"
        ),
        patch(
            f"{MODULE}.requests.Session"
        ) as mock_session,
    ):
        configure_session(
            mock_session,
            response,
        )

        result = downloader.download(URL)

    assert result.file_size_bytes == len(content)

    assert (
        result.temporary_path.read_bytes()
        == content
    )

    result.temporary_path.unlink()

def test_unapproved_hostname(downloader):
    with pytest.raises(
        DocumentDownloadError
    ):
        downloader.download(
            "https://example.com/test.pdf"
        )

def test_size_limit(downloader):
    response = make_response(
        chunks=[b"x" * 2048],
    )

    with (
        patch(
            f"{MODULE}.validate_public_url"
        ),
        patch(
            f"{MODULE}.requests.Session"
        ) as mock_session,
    ):
        configure_session(
            mock_session,
            response,
        )

        with pytest.raises(
            DocumentTooLargeError
        ):
            downloader.download(URL)

    assert not list(
        (
            downloader.storage.root
            / "temporary"
        ).iterdir()
    )

def test_login_required(downloader):
    response = make_response(
        status=401,
        content_type="text/html",
        chunks=[b"<html>Login required</html>"],
    )

    with (
        patch(
            f"{MODULE}.validate_public_url"
        ),
        patch(
            f"{MODULE}.requests.Session"
        ) as mock_session,
    ):
        configure_session(
            mock_session,
            response,
        )

        with pytest.raises(
            DocumentAccessBlockedError
        ):
            downloader.download(URL)

    (
        downloader.intervention_manager
        .record_access_result
        .assert_called()
    )

def test_unapproved_redirect(downloader):
    response = make_response(
        status=302,
        headers={
            "Location": (
                "https://example.com/test.pdf"
            )
        },
    )

    with (
        patch(
            f"{MODULE}.validate_public_url"
        ),
        patch(
            f"{MODULE}.requests.Session"
        ) as mock_session,
    ):
        session = configure_session(
            mock_session,
            response,
        )

        with pytest.raises(
            DocumentDownloadError
        ):
            downloader.download(URL)

        assert session.get.call_count == 1

def test_retryable_http_failure(downloader):
    response = make_response(
        status=503,
    )

    with (
        patch(
            f"{MODULE}.validate_public_url"
        ),
        patch(
            f"{MODULE}.requests.Session"
        ) as mock_session,
    ):
        configure_session(
            mock_session,
            response,
        )

        with pytest.raises(
            DocumentDownloadError
        ) as error:
            downloader.download(URL)

    assert error.value.retryable is True

def test_valid_content_length(downloader):
    content = b"%PDF-1.7 test"

    response = make_response(
        chunks=[content],
        headers={
            "Content-Type": "application/pdf",
            "Content-Length": str(len(content)),
        },
    )

    with (
        patch(
            f"{MODULE}.validate_public_url"
        ),
        patch(
            f"{MODULE}.requests.Session"
        ) as mock_session,
    ):
        configure_session(
            mock_session,
            response,
        )

        result = downloader.download(URL)

        assert result.file_size_bytes == len(content)
        assert result.temporary_path.read_bytes() == content

def test_content_length_exceeds_limit(downloader):
    response = make_response(
        chunks=[b"%PDF-1.7 test"],
        headers={
            "Content-Type": "application/pdf",
            "Content-Length": "2048",
        },
    )

    with (
        patch(
            f"{MODULE}.validate_public_url"
        ),
        patch(
            f"{MODULE}.validate_public_url"
        ),
        patch(
            f"{MODULE}.requests.Session"
        ) as mock_session,
    ):
        configure_session(
            mock_session,
            response,
        )

        with pytest.raises(DocumentTooLargeError):
            downloader.download(URL)

    def test_content_length_mismatch(downloader):
        content = b"%PDF-1.7 test"

        response = make_response(
            chunks=[content],
            headers={
                "Content-Type": "application/pdf",
                "Content_Length": str(len(content) + 10),
            },
        )

        with (
            patch(
                f"{MODULE}.validate_pubklic_url"
            ),
            patch(
                f"{MODULE}.requests.Session"
            ) as mock_session,
        ):
            configure_session(
                mock_session,
                response,
            )

            with pytest.raises(DocumentDownloadError):
                downloader.download(URL)