import os
import stat
from pathlib import Path

from app.collectors.archive_extraction.extractor import (
    prepare_archive,
)
from app.collectors.archive_extraction.models import (
    ArchiveCandidate,
    ArchiveExtractionResult,
    ArchiveLimits,
    ArchiveRejectedError,
    ArchiveStatus,
)
from app.collectors.archive_extraction.repository import (
    lock_archive,
    save_archive_member,
    save_archive_outcome,
    save_child_document,
)
from app.collectors.document_acquisition.checksum import (
    calculate_sha256,
)
from app.collectors.document_acquisition.models import (
    DocumentStorageError,
)


class ArchiveExtractionService:
    def __init__(
        self,
        engine,
        storage,
        *,
        limits: ArchiveLimits,
        max_archive_bytes: int,
        enabled: bool = False,
        max_attempts: int = 3,
    ):
        self.engine = engine
        self.storage = storage
        self.limits = limits
        self.max_archive_bytes = max_archive_bytes
        self.enabled = enabled
        self.max_attempts = max_attempts

    def verify_archive(
        self,
        candidate: ArchiveCandidate,
    ) -> Path:
        """Verifies the original stored archive"""

        self.storage.initialize()

        path = self.storage.get_path(
            candidate.storage_key
        )

        self.storage.ensure_private_directory(
            path.parent
        )

        info = path.lstat()

        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
        ):
            raise DocumentStorageError(
                "Invalid stored archive"
            )

        if path.suffix != ".zip":
            raise DocumentStorageError(
                "Invalid archive storage extension"
            )

        if info.st_size != candidate.file_size_bytes:
            raise DocumentStorageError(
                "Stored archive size mismatch"
            )

        if info.st_size > self.max_archive_bytes:
            raise ArchiveRejectedError(
                "Original archive exceeds size limit"
            )

        expected_hash = candidate.sha256_hash.lower()

        if (
            path.stem != expected_hash
            or calculate_sha256(path) != expected_hash
        ):
            raise DocumentStorageError(
                "Stored archive checksum mismatch"
            )
        
        return path

    def extract(
        self,
        version_id: int,
    ) -> ArchiveExtractionResult | None:
        if not self.enabled:
            raise RuntimeError(
                "Archive extraction is disabled"
            )

        with self.engine.begin() as connection:
            candidate = lock_archive(
                connection,
                version_id=version_id,
                max_attempts=self.max_attempts,
            )

            if candidate is None:
                return None

            def fail(
                status: ArchiveStatus,
                message: str,
            ) -> ArchiveExtractionResult:
                save_archive_outcome(
                    connection,
                    candidate=candidate,
                    status=status,
                    max_attempts=self.max_attempts,
                    error_message=message,
                )

                return ArchiveExtractionResult(
                    version_id=version_id,
                    status=status,
                    error_message=message,
                )
            
            prepared = []

            try:
                archive_path = self.verify_archive(
                    candidate
                )

                with prepare_archive(
                    archive_path,
                    self.storage,
                    self.limits,
                ) as members:
                    for member in members:
                        stored = None

                        if (
                            member.temporary_path is not None
                            and member.validation is not None
                        ):
                            stored = self.storage.store(
                                member.temporary_path,
                                member.validation,
                            )

                        prepared.append(
                            (member, stored)
                        )

            except ArchiveRejectedError as exc:
                return fail(
                    ArchiveStatus.REJECTED,
                    str(exc),
                )

            except (
                DocumentStorageError,
                OSError,
            ):
                return fail(
                    ArchiveStatus.FAILED,
                    "Archive file or storage failure",
                )

            stored_count = sum(
                stored is not None
                for _, stored in prepared
            )

            skipped_count = (
                len(prepared) - stored_count
            )

            status = (
                ArchiveStatus.EXTRACTED
                if stored_count > 0
                and skipped_count == 0
                else ArchiveStatus.PARTIAL
            )

            save_archive_outcome(
                connection,
                candidate=candidate,
                status=status,
                max_attempts=self.max_attempts,
                error_message=(
                    "Archive contains no importable files"
                    if stored_count == 0
                    else None
                ),
            )

            for member, stored in prepared:
                child_version_id = None

                if stored is not None:
                    child_version_id = save_child_document(
                        connection,
                        candidate=candidate,
                        member=member,
                        stored=stored,
                    )

                save_archive_member(
                    connection,
                    candidate=candidate,
                    member=member,
                    child_version_id=child_version_id,
                )

            return ArchiveExtractionResult(
                version_id=version_id,
                status=status,
                documents_stored=stored_count,
                documents_skipped=skipped_count,
            )