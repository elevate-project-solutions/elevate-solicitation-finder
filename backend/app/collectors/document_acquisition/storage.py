import os
import re
import stat
import tempfile
from pathlib import Path

from app.collectors.document_acquisition.checksum import (
    calculate_sha256,
)
from app.collectors.document_acquisition.models import (
    DocumentStorageError,
    StoredDocument,
    ValidatedDocument,
)

STORAGE_KEY_PATTERN = re.compile(
    r"objects/([0-9a-f]{2})/"
    r"([0-9a-f]{64})"
    r"\.(pdf|doc|docx|xls|xlsx|csv|zip)"
)

class DocumentFileStorage:
    def __init__(self, root: Path):
        self.root = root.expanduser()

    def ensure_private_directory(
        self,
        path: Path,
    ) -> None:
        path.mkdir(
            mode=0o700,
            parents=True,
            exist_ok=True,
        )

        info = path.lstat()

        if not stat.S_ISDIR(info.st_mode):
            raise DocumentStorageError(
                "Invalid storage directory"
            )

        if info.st_uid != os.getuid():
            raise DocumentStorageError(
                "Invalid storage directory owner"
            )

        if info.st_mode & 0o077:
            raise DocumentStorageError(
                "Storage directory permissions "
                "are too broad"
            )

    def initialize(self) -> None:
        self.ensure_private_directory(
            self.root
        )

        self.ensure_private_directory(
            self.root / "temporary"
        )
        
        self.ensure_private_directory(
            self.root / "objects"
        )

    def create_temporary_path(self) -> Path:
        self.initialize()

        descriptor, name = tempfile.mkstemp(
            dir=self.root / "temporary",
            suffix=".download.part",
        )

        os.close(descriptor)

        return Path(name)
    
    def get_path(
        self,
        storage_key: str,
    ) -> Path:
        match = STORAGE_KEY_PATTERN.fullmatch(
            storage_key
        )

        if not match:
            raise DocumentStorageError(
                "Invalid document storage key"
            )

        prefix, digest, _ = match.groups()

        if prefix != digest[:2]:
            raise DocumentStorageError(
                "Invalid storage key prefix"
            )
        
        return self.root / storage_key

    def store(
        self,
        temporary_path: Path,
        validation: ValidatedDocument,
    ) -> StoredDocument:
        self.initialize()

        if (
            temporary_path.parent.resolve()
            != (self.root / "temporary").resolve()
        ):
            raise DocumentStorageError(
                "File is outside temporary storage"
            )

        info = temporary_path.lstat()

        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
        ):
            raise DocumentStorageError(
                "Invalid temporary document"
            )

        digest = calculate_sha256(
            temporary_path
        )

        file_size = info.st_size

        storage_key = (
            f"objects/{digest[:2]}/"
            f"{digest}{validation.extension}"
        )

        destination = self.get_path(
            storage_key
        )

        self.ensure_private_directory(
            destination.parent
        )

        try: 
            os.chmod(
                temporary_path,
                0o600,
            )

            try:
                os.link(
                    temporary_path,
                    destination,
                )

            except FileExistsError:
                existing = destination.lstat()

                if (
                    not stat.S_ISREG(existing.st_mode)
                    or existing.st_uid != os.getuid()
                    or existing.st_mode & 0o077
                ):
                    raise DocumentStorageError(
                        "Invalid existing stored file"
                    ) from None
                
                if (
                    calculate_sha256(destination)
                    != digest
                ):
                    raise DocumentStorageError(
                        "Stored document checksum mismatch"
                    ) from None

            temporary_path.unlink()

        except OSError:
            raise DocumentStorageError(
                "Unable to store document"
            ) from None

        return StoredDocument(
            storage_key=storage_key,
            sha256_hash=digest,
            file_size_bytes=file_size,
            mime_type=validation.mime_type,
        )