from app.collectors.document_acquisition.models import (
    AcquisitionResult,
    DocumentAccessBlockedError,
    DocumentDownloadError,
    DocumentStorageError,
    DocumentValidationError,
    DownloadStatus,
    UnsupportedDocumentError,
)
from app.collectors.document_acquisition.repository import (
    lock_candidate,
    record_attempt,
    save_download_failure,
    save_downloaded_document,
)
from app.collectors.document_acquisition.validation import (
    validate_document,
)

class DocumentAcquisitionService:
    def __init__(
        self,
        engine,
        downloader,
        storage,
        *,
        enabled: bool = False,
        max_size_bytes: int,
        max_attempts: int = 3,
    ):
        self.engine = engine
        self.downloader = downloader
        self.storage = storage
        self.enabled = enabled
        self.max_size_bytes = max_size_bytes
        self.max_attempts = max_attempts

    def acquire(
        self,
        version_id: int,
    ) -> AcquisitionResult | None:
        if not self.enabled:
            raise DocumentDownloadError(
                "Document acquisition is disabled"
            )

        temporary_path = None

        with self.engine.begin() as connection:
            candidate = lock_candidate(
                connection,
                version_id=version_id,
                max_attempts=self.max_attempts,
            )

            if candidate is None:
                return None

            attempt_count = record_attempt(
                connection,
                version_id=version_id,
            )

            def fail(
                status,
                message,
                *,
                retryable=False,
            ):
                save_download_failure(
                    connection,
                    version_id=version_id,
                    status=status,
                    error_message=message,
                    retryable=retryable,
                    attempt_count=attempt_count,
                    max_attempts=self.max_attempts,
                )

                return AcquisitionResult(
                    version_id=version_id,
                    status=status,
                    error_message=message,
                )

            try:
                downloaded = (
                    self.downloader.download(
                        candidate.source_url
                    )
                )

                temporary_path = (
                    downloaded.temporary_path
                )

                validation = validate_document(
                    temporary_path,
                    file_name=candidate.file_name,
                    max_size_bytes=self.max_size_bytes,
                )

                stored = self.storage.store(
                    temporary_path,
                    validation,
                )

                save_downloaded_document(
                    connection,
                    version_id=version_id,
                    document=stored,
                )

                return AcquisitionResult(
                    version_id=version_id,
                    status=DownloadStatus.DOWNLOADED,
                    storage_key=self.storage.storage_key,
                )

            except DocumentAccessBlockedError:
                return fail(
                    DownloadStatus.BLOCKED,
                    "Manual intervention required",
                )

            except UnsupportedDocumentError:
                return fail(
                    DownloadStatus.UNSUPPORTED,
                    "Unsupported document format",
                )

            except DocumentValidationError:
                return fail(
                    DownloadStatus.FAILED,
                    "Document validation failed",
                )

            except DocumentDownloadError as exc:
                return fail(
                    DownloadStatus.FAILED,
                    str(exc),
                    retryable=exc.retryable,
                )

            except (DocumentStorageError, OSError):
                return fail(
                    DownloadStatus.FAILED,
                    "Document storage failed",
                    retryable=True,
                )

            finally:
                if temporary_path is not None:
                    temporary_path.unlink(
                        missing_ok=True
                    )