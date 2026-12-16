from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from app.collectors.document_acquisition.models import (
    ValidatedDocument,
)

MIB = 1024 *1024

class ArchiveStatus(StrEnum):
    EXTRACTED = "extracted"
    PARTIAL = "partial"
    REJECTED = "rejected"
    FAILED = "failed"

class ArchiveMemberStatus(StrEnum):
    STORED= "stored"
    UNSUPPORTED = "unsupported"
    INVALID = "invalid"
    NESTED_ARCHIVE = "nested_archive"

class ArchiveRejectedError(Exception):
    """An archive violates extraction safety rules"""

@dataclass(frozen=True)
class ArchiveLimits:
    max_entries: int = 2000
    max_member_bytes: int = 100 * MIB
    max_total_bytes: int = 500 * MIB
    max_compression_ratio: int = 100
    max_path_length: int = 512
    max_path_depth: int = 10
    timeout_seconds: int = 180

@dataclass(frozen=True)
class ArchiveCandidate:
    version_id: int
    document_id: int
    solicitation_id: int
    file_name: str
    storage_key: str
    sha256_hash: str
    file_size_bytes: int
    attempt_count: int

@dataclass(frozen=True)
class PreparedMember:
    member_path: str
    file_size_bytes: int
    status: ArchiveMemberStatus
    temporary_path: Path | None = None
    validation: ValidatedDocument | None = None
    error_message: str | None = None

@dataclass(frozen=True)
class ArchiveExtractionResult:
    version_id: int
    status: ArchiveStatus
    documents_stored: int = 0
    documents_skipped: int = 0
    error_message: str | None = None