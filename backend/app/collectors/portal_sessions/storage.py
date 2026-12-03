"""Secure filesystem storage for encrypted portal sessions"""

import os
import stat
import tempfile
from pathlib import Path
from uuid import UUID

from app.collectors.portal_sessions.models import (
    SessionStorageError,
)


class SessionFileStorage:
    """Stores encrypted session files"""

    MAX_FILE_SIZE = 16 * 1024 * 1024

    def __init__(self, root: Path):
        self.root = root.expanduser()

    def initialize(self) -> None:
        try:
            self.root.mkdir(
                mode=0o700,
                parents=True,
                exist_ok=True,
            )

            metadata = self.root.lstat()

            if not stat.S_ISDIR(metadata.st_mode):
                raise SessionStorageError(
                    "Invalid session storage directory"
                )

            if metadata.st_uid != os.getuid():
                raise SessionStorageError(
                    "Invalid session directory owner"
                )

            if metadata.st_mode & 0o077:
                raise SessionStorageError(
                    "Session directory permissions are too broad"
                )

        except OSError:
            raise SessionStorageError(
                "Unable to initialize session storage"
            ) from None

    def get_path(self, storage_key: UUID) -> Path:
        if not isinstance(storage_key, UUID):
            raise SessionStorageError(
                "Invalid session storage identifier"
            )

        return self.root / f"{storage_key}.session.enc"

    def write(
        self,
        storage_key: UUID,
        encrypted: bytes,
    ) -> None:
        self.initialize()

        if len(encrypted) > self.MAX_FILE_SIZE:
            raise SessionStorageError(
                "Session payload exceeds storage limit"
            )

        destination = self.get_path(storage_key)
        temporary_path = None

        try:
            with tempfile.NamedTemporaryFile(
                dir=self.root,
                prefix=".session-",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)

                os.fchmod(
                    temporary.fileno(),
                    0o600,
                )

                temporary.write(encrypted)
                temporary.flush()
                os.fsync(temporary.fileno())

            os.replace(
                temporary_path,
                destination,
            )

        except OSError:
            raise SessionStorageError(
                "Unable to save encrypted session"
            ) from None

        finally:
            if temporary_path is not None:
                temporary_path.unlink(
                    missing_ok=True
                )

    def read(self, storage_key: UUID) -> bytes:
        self.initialize()

        path = self.get_path(storage_key)

        try:
            descriptor = os.open(
                path,
                os.O_RDONLY | os.O_NOFOLLOW,
            )

            with os.fdopen(descriptor, "rb") as file:
                metadata = os.fstat(file.fileno())

                if (
                    not stat.S_ISREG(metadata.st_mode)
                    or metadata.st_uid != os.getuid()
                    or metadata.st_mode & 0o077
                ):
                    raise SessionStorageError(
                        "Unsafe session file"
                    )

                encrypted = file.read(
                    self.MAX_FILE_SIZE + 1
                )

                if len(encrypted) > self.MAX_FILE_SIZE:
                    raise SessionStorageError(
                        "Session file exceeds storage limit"
                    )
                
                return encrypted

        except OSError:
            raise SessionStorageError(
                "Unable to save encrypted session"
            ) from None

    def delete(self, storage_key: UUID) -> None:
        self.initialize()

        try:
            self.get_path(storage_key).unlink(
                missing_ok=True
            )

        except OSError:
            raise SessionStorageError(
                "Unable to delete session file"
            ) from None