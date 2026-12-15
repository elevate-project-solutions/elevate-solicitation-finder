import os
import time
from urllib.parse import (
    urldefrag,
    urljoin,
    urlparse,
)

import requests

from app.collectors.document_acquisition.models import (
    DocumentAccessBlockedError,
    DocumentDownloadError,
    DocumentTooLargeError,
    DownloadedDocument,
)
from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)
from app.collectors.esbd_external_links import (
    identify_provider,
)
from app.collectors.external_portal_checker import (
    MAX_REDIRECTS,
    REDIRECT_CODES,
    classify_access,
    validate_public_url,
)
from app.collectors.portal_sessions.intervention import (
    ManualInterventionRequired,
    get_intervention_reason,
)

SAMPLE_SIZE = 256 * 1024

RETRYABLE_HTTP_STATUSES = {
    408,
    429,
    500,
    502,
    503,
    504
}

ESBD_DOWNLOAD_HOSTS = frozenset(
    {
        "txsmartbuy.gov",
        "www.txsmartbuy.gov",
    }
)

class DocumentDownloader:
    def __init__(
        self,
        storage: DocumentFileStorage,
        *,
        max_size_bytes: int,
        timeout_seconds: int,
        intervention_manager,
        allowed_hosts: frozenset[str],
    ):
        self.storage = storage
        self.max_size_bytes = max_size_bytes
        self.timeout_seconds = timeout_seconds
        self.intervention_manager = (
            intervention_manager
        )
        self.allowed_hosts = allowed_hosts

    def validate_destination(
        self,
        url: str,
    ) -> str:
        hostname = urlparse(url).hostname

        if hostname not in self.allowed_hosts:
            raise DocumentDownloadError(
                "Download hostname is not approved"
            )
        
        validate_public_url(url)

        return hostname
    
    def check_access(
        self,
        hostname: str,
        url: str,
    ) -> None:
        self.intervention_manager.require_access_allowed(
            provider=identify_provider(url) or "unknown",
            portal_hostname=hostname,
        )

    def record_restriction(
        self,
        url: str,
        access_status: str,
    ) -> None:
        hostname = urlparse(url).hostname

        self.intervention_manager.record_access_result(
            provider=identify_provider(url) or "unknown",
            portal_hostname=hostname,
            access_status=access_status,
        )

    def download(
        self,
        url: str,
    ) -> DownloadedDocument:
        temporary_path = (
            self.storage.create_temporary_path()
        )

        completed = False

        current_url = urldefrag(url)[0]

        visited = set()

        started = time.monotonic()

        try:
            with requests.Session() as session:
                session.trust_env = False

                for _ in range(MAX_REDIRECTS + 1):
                    if (
                        time.monotonic() - started
                        > self.timeout_seconds
                    ):
                        raise DocumentDownloadError(
                            "Download time limit exceeded",
                            retryable=True,
                        )

                    if current_url in visited:
                        raise DocumentDownloadError(
                            "Download redirect loop"
                        )

                    hostname = (
                        self.validate_destination(
                            current_url
                        )
                    )

                    self.check_access(
                        hostname,
                        current_url,
                    )

                    visited.add(current_url)

                    session.cookies.clear()

                    with session.get(
                        current_url,
                        stream=True,
                        allow_redirects=False,
                        timeout=(5, 15),
                        headers={
                            "User-Agent": (
                                "ElevateSolicitationFinder/0.1"
                            ),
                            "Accept": "*/*",
                            "Accept-Encoding": "identity",
                        },
                    ) as response:
                        status = response.status_code

                        if status in REDIRECT_CODES:
                            location = response.headers.get(
                                "Location"
                            )

                            if not location:
                                raise DocumentDownloadError(
                                    "Redirect missing destination"
                                )
                            
                            current_url = urldefrag(
                                urljoin(
                                    current_url,
                                    location,
                                )
                            )[0]

                            continue

                        content_type = (
                            response.headers.get(
                                "Content-Type",
                                "",
                            )
                        )

                        chunks = response.iter_content(
                            chunk_size=65536
                        )

                        sample = bytearray()

                        while len(sample) < SAMPLE_SIZE:
                            if (
                                time.monotonic() - started
                                > self.timeout_seconds
                            ):
                                raise DocumentDownloadError(
                                    "Download time limit exceeded",
                                    retryable=True,
                                )

                            chunk = next(chunks, None)

                            if chunk is None:
                                break

                            sample.extend(chunk)

                            if (
                                len(sample)
                                > self.max_size_bytes
                            ):
                                raise DocumentTooLargeError(
                                    "Document exceeds size limit"
                                )

                        access_status, _ = classify_access(
                            status,
                            content_type,
                            bytes(sample),
                        )

                        if get_intervention_reason(
                            access_status
                        ) is not None:
                            self.record_restriction(
                                current_url,
                                access_status,
                            )

                            if current_url != url:
                                self.record_restriction(
                                    url,
                                    access_status,
                                )
                            
                            raise DocumentAccessBlockedError(
                                "Manual intervention required"
                            )

                        if status != 200:
                            raise DocumentDownloadError(
                                f"Download returned HTTP {status}",
                                retryable=(
                                    status
                                    in RETRYABLE_HTTP_STATUSES
                                ),
                            )

                        media_type = (
                            content_type
                            .split(";")[0]
                            .strip()
                            .lower()
                        )

                        if media_type in {
                            "text/html",
                            "application/xhtml+xml",
                        }:
                            raise DocumentDownloadError(
                                "HTML returned instead of document"
                            )

                        content_length = (
                            response.headers.get(
                                "Content-Length"
                            )
                        )

                        if content_length:
                            try:
                                expected_size = int(
                                    content_length
                                )
                            except ValueError:
                                raise DocumentDownloadError(
                                    "Invalid Content-Length"
                                ) from None
                            
                            if expected_size < 0:
                                raise DocumentDownloadError(
                                    "Invalid Content-Length"
                                )

                            if (
                                expected_size
                                > self.max_size_bytes
                            ):
                                raise DocumentTooLargeError(
                                    "Document exceeds size limit"
                                )

                        total = len(sample)

                        with temporary_path.open(
                            "wb"
                        ) as file:
                            file.write(sample)

                            for chunk in chunks:
                                if (
                                    time.monotonic() - started
                                    > self.timeout_seconds
                                ):
                                    raise DocumentDownloadError(
                                        "Download time limit exceeded",
                                        retryable=True,
                                    )

                                total += len(chunk)

                                if (
                                    total
                                    > self.max_size_bytes
                                ):
                                    raise DocumentTooLargeError(
                                        "Document exceeds size limit"
                                    )

                                file.write(chunk)

                            file.flush()
                            os.fsync(file.fileno())

                        if total == 0:
                            raise DocumentDownloadError(
                                "Empty document response"
                            )

                        if (
                            content_length
                            and not response.headers.get(
                                "Content-Encoding"
                            )
                            and total != expected_size
                        ):
                            raise DocumentDownloadError(
                                "Incomplete document download",
                                retryable=True,
                            )

                        completed = True

                        return DownloadedDocument(
                            temporary_path=temporary_path,
                            file_size_bytes=total,
                        )

                raise DocumentDownloadError(
                    "Download redirect limit exceeded"
                )

        except ManualInterventionRequired:
            raise DocumentAccessBlockedError(
                "Existing manual intervention blocks download"
            ) from None
        
        except requests.exceptions.SSLError:
            raise DocumentDownloadError(
                "TLS verification failed"
            ) from None

        except requests.RequestException:
            raise DocumentDownloadError(
                "HTTP download failed",
                retryable=True,
            ) from None

        except ValueError:
            raise DocumentDownloadError(
                "Invalid download destination"
            ) from None

        except OSError:
            raise DocumentDownloadError(
                "Download I/O failure",
                retryable=True
            ) from None

        finally:
            if not completed:
                temporary_path.unlink(
                    missing_ok=True
                )