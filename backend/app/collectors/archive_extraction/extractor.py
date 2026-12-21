import ntpath
import stat
import time
import unicodedata
import zipfile
import zlib
from contextlib import ExitStack, contextmanager
from pathlib import Path

from app.collectors.archive_extraction.models import (
    ArchiveLimits,
    ArchiveMemberStatus,
    ArchiveRejectedError,
    PreparedMember,
)
from app.collectors.document_acquisition.models import (
    DocumentFormat,
    DocumentValidationError,
    UnsupportedDocumentError,
)
from app.collectors.document_acquisition.validation import (
    validate_document,
)

CHUNK_SIZE = 64 *1024

SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".csv",
}

ALLOWED_COMPRESSION = {
    zipfile.ZIP_STORED,
    zipfile.ZIP_DEFLATED,
}

def check_deadline(deadline: float) -> None:
    if time.monotonic() >= deadline:
        raise ArchiveRejectedError(
            "Archive extraction time limit exceeded"
        )

def validate_member_path(
    name: str,
    limits: ArchiveLimits,
) -> str:
    """Rejects unsafe and ambiguous archive paths"""

    if not name or len(name) > limits.max_path_length:
        raise ArchiveRejectedError(
            "Invalid archive member path length"
        )

    if any(
        unicodedata.category(char).startswith("C")
        for char in name
    ):
        raise ArchiveRejectedError(
            "Control character in archive path"
        )

    if "\\" in name or ":" in name:
        raise ArchiveRejectedError(
            "Unsupported archive path separator"
        )

    drive, _ = ntpath.splitdrive(name)

    if drive or name.startswith("/"):
        raise ArchiveRejectedError(
            "Absolute archive path"
        )
    
    normalized = name.removesuffix("/")

    parts = normalized.split("/")

    if any(
        part in {"", ".", ".."}
        for part in parts
    ):
        raise ArchiveRejectedError(
            "Unsafe archive path component"
        )

    if len(parts) > limits.max_path_depth:
        raise ArchiveRejectedError(
            "Archive path depth exceeded"
        )

    if any(
        part.endswith((" ", "."))
        for part in parts
    ):
        raise ArchiveRejectedError(
            "Ambiguous archive path component"
        )

    return normalized

def inspect_members(
    archive: zipfile.ZipFile,
    limits: ArchiveLimits,
    deadline: float,
) -> list[zipfile.ZipInfo]:
    """Inspects archive metadata before extracting files"""

    entries = archive.infolist()

    if len(entries) > limits.max_entries:
        raise ArchiveRejectedError(
            "Archive contains too many entries"
        )

    total_bytes = 0

    seen_paths: dict[str, bool] = {}

    for entry in entries:
        check_deadline(deadline)

        path = validate_member_path(
            entry.orig_filename,
            limits,
        )

        canonical = unicodedata.normalize(
            "NFC",
            path,
        ).casefold()

        if canonical in seen_paths:
            raise ArchiveRejectedError(
                "Duplicate archive member path"
            )

        seen_paths[canonical] = entry.is_dir()

        if entry.flag_bits & 0x1:
            raise ArchiveRejectedError(
                "Encrypted archive member"
            )

        mode = entry.external_attr >> 16
        file_type = stat.S_IFMT(mode)

        if file_type not in {
            0,
            stat.S_IFREG,
            stat.S_IFDIR,
        }:
            raise ArchiveRejectedError(
                "Symbolic link or special archive file"
            )

        if (
            file_type == stat.S_IFDIR
            and not entry.is_dir()
        ):
            raise ArchiveRejectedError(
                "Inconsistent directory metadata"
            )

        if (
            file_type == stat.S_IFREG
            and entry.is_dir()
        ):
            raise ArchiveRejectedError(
                "Inconsistent file metadata"
            )

        if entry.compress_type not in ALLOWED_COMPRESSION:
            raise ArchiveRejectedError(
                "Unsupported ZIP compression method"
            )

        if entry.file_size > limits.max_member_bytes:
            raise ArchiveRejectedError(
                "Archive member exceeds size limit"
            )

        if entry.is_dir() and entry.file_size != 0:
            raise ArchiveRejectedError(
                "Directory contains unexpected data"
            )
        
        if (
            entry.file_size
            > entry.compress_size
            * limits.max_compression_ratio
        ):
            raise ArchiveRejectedError(
                "Archive compression ratio exceeded"
            )

        total_bytes += entry.file_size

        if total_bytes > limits.max_total_bytes:
            raise ArchiveRejectedError(
                "Total archive size limit exceeded"
            )

    # Reject a file that is also used as a directory
    for path in seen_paths:
        parts = path.split("/")

        for index in range(1, len(parts)):
            parent = "/".join(parts[:index])

            if (
                parent in seen_paths
                and not seen_paths[parent]
            ):
                raise ArchiveRejectedError(
                    "Conflicting archive file paths"
                )

    return entries

def stream_member(
    archive: zipfile.ZipFile,
    entry: zipfile.ZipInfo,
    destination,
    *,
    limits: ArchiveLimits,
    remaining_bytes: int,
    deadline: float,
) -> int:
    """Reads a member without trusting its declared size"""

    actual_size = 0

    with archive.open(entry, "r") as source:
        while True:
            check_deadline(deadline)

            chunk = source.read(CHUNK_SIZE)

            if not chunk:
                break

            actual_size += len(chunk)

            if (
                actual_size > limits.max_member_bytes
                or actual_size > remaining_bytes
                or actual_size > entry.file_size
            ):
                raise ArchiveRejectedError(
                    "Actual decompressed size exceeded limit"
                )

            if destination is not None:
                destination.write(chunk)

    if actual_size != entry.file_size:
        raise ArchiveRejectedError(
            "Archive member size mismatch"
        )

    return actual_size

def prepare_member(
    member_path: str,
    temporary_path: Path,
    size: int,
    limits: ArchiveLimits,
    deadline: float,
) -> PreparedMember:
    "Validates an extracted member's document format"

    extension = Path(member_path).suffix.lower()

    if extension == ".zip":
        return PreparedMember(
            member_path=member_path,
            file_size_bytes=size,
            status=ArchiveMemberStatus.NESTED_ARCHIVE,
            error_message="Nested ZIP extraction disabled",
        )

    if extension not in SUPPORTED_EXTENSIONS:
        return PreparedMember(
            member_path=member_path,
            file_size_bytes=size,
            status=ArchiveMemberStatus.UNSUPPORTED,
            error_message="Unsupported file extension",
        )

    try:
        validation = validate_document(
            temporary_path,
            file_name=member_path,
            max_size_bytes=limits.max_member_bytes,
        )

        if validation.format in {
            DocumentFormat.DOCX,
            DocumentFormat.XLSX,
        }:
            # Office documents are ZIP based containers
            # Inspect their metadata but preserve them intact
            with zipfile.ZipFile(temporary_path) as office:
                inspect_members(
                    office,
                    limits,
                    deadline,
                )

    except UnsupportedDocumentError:
        return PreparedMember(
            member_path=member_path,
            file_size_bytes=size,
            status=ArchiveMemberStatus.UNSUPPORTED,
            error_message="Unsupported document format",
        )

    except (
        DocumentValidationError,
        ArchiveRejectedError,
        zipfile.BadZipFile,
    ):
        return PreparedMember(
            member_path=member_path,
            file_size_bytes=size,
            status=ArchiveMemberStatus.INVALID,
            error_message="Document validation failed"
        )

    check_deadline(deadline)

    return PreparedMember(
        member_path=member_path,
        file_size_bytes=size,
        status=ArchiveMemberStatus.STORED,
        temporary_path=temporary_path,
        validation=validation,
    )

@contextmanager
def prepare_archive(
    archive_path: Path,
    storage,
    limits: ArchiveLimits,
):
    """
    Stages validated files before publishing any documents.
    
    All temporary files are cleaned up finished.
    """

    deadline = (
        time.monotonic()
        + limits.timeout_seconds
    )

    members = []
    total_bytes = 0

    with ExitStack() as cleanup:
        try:
            with zipfile.ZipFile(archive_path) as archive:
                entries = inspect_members(
                    archive,
                    limits,
                    deadline,
                )

                if "[Content_Types].xml" in archive.namelist():
                    raise ArchiveRejectedError(
                        "Office package is not a soliciation ZIP"
                    )

                for entry in entries:
                    check_deadline(deadline)

                    if entry.is_dir():
                        stream_member(
                            archive,
                            entry,
                            None,
                            limits=limits,
                            remaining_bytes=0,
                            deadline=deadline,
                        )
                        continue

                    temporary_path = (
                        storage.create_temporary_path()
                    )

                    cleanup.callback(
                        temporary_path.unlink,
                        missing_ok=True,
                    )

                    with temporary_path.open("wb") as output:
                        size = stream_member(
                            archive,
                            entry,
                            output,
                            limits=limits,
                            remaining_bytes=(
                                limits.max_total_bytes
                                - total_bytes
                            ),
                            deadline=deadline,
                        )

                    total_bytes += size

                    member = prepare_member(
                        entry.filename,
                        temporary_path,
                        size,
                        limits,
                        deadline,
                    )

                    members.append(member)

                    if member.temporary_path is None:
                        temporary_path.unlink(
                            missing_ok=True
                        )

        except (
            zipfile.BadZipFile,
            NotImplementedError,
            RuntimeError,
            EOFError,
            UnicodeError,
            zlib.error,
        ):
            raise ArchiveRejectedError(
                "Corrupt or unsupported ZIP archive"
            ) from None

        check_deadline(deadline)

        yield members