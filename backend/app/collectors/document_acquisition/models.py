from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class DocumentFormat(StrEnum):
    PDF = "pdf"
    DOC = "doc"
    DOCX = "docx"
    XLS = "xls"
    XLSX = "xlsx"
    CSV = "csv"
    ZIP = "zip"


class DownloadStatus(StrEnum):
    PENDING = "pending"
    DOWNLOADED = "downloaded"
    FAILED = "failed"
    BLOCKED = "blocked"
    UNSUPPORTED = "unsupported"


class DocumentAcquistionError(Exception):
    """Base exception for document acquisition"""


class DocumentValidationError(DocumentAcquistionError):
    pass


class UnsupportedDocumentError(DocumentValidationError):
    pass


class DocumentTooLargeError(DocumentValidationError):
    pass


class DocumentStorageError(DocumentAcquistionError):
    pass


class DocumentDownloadError(DocumentAcquistionError):
    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
    ):
        super().__init__(message)
        self.retryable = retryable


class DocumentAccessBlockedError(DocumentAcquistionError):
    pass


@dataclass(frozen=True)
class ValidatedDocument:
    format: DocumentFormat
    mime_type: str
    extension: str


@dataclass(frozen=True)
class DownloadedDocument:
    temporary_path: Path
    file_size_bytes: int


@dataclass(frozen=True)
class StoredDocument:
    storage_key: str
    sha256_hash: str
    file_size_bytes: int
    mime_type: str


@dataclass(frozen=True)
class DocumentCandidate:
    version_id: int
    document_id: int
    solicitation_id: int
    file_name: str
    source_url: str


@dataclass(frozen=True)
class AcquisitionResult:
    version_id: int
    status: DownloadStatus
    storage_key: str | None = None
    error_message: str | None = None
