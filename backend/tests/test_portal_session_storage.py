from uuid import uuid4

import pytest

from app.collectors.portal_sessions.models import (
    SessionStorageError,
)
from app.collectors.portal_sessions.storage import (
    SessionFileStorage,
)


def test_write_and_read(tmp_path):
    storage = SessionFileStorage(
        tmp_path / "sessions"
    )

    storage_key = uuid4()

    storage.write(storage_key, b"encrypted-data")

    assert storage.read(
        storage_key
    ) == b"encrypted-data"

def test_private_directory_permissions(tmp_path):
    storage = SessionFileStorage(
        tmp_path / "sessions"
    )

    storage.initialize()

    assert storage.root.stat().st_mode & 0o777 == 0o700

def test_private_file_permissions(tmp_path):
    storage = SessionFileStorage(
        tmp_path / "sessions"
    )

    storage_key = uuid4()

    storage.write(storage_key, b"encrypted")

    path = storage.get_path(storage_key)

    assert path.stat().st_mode & 0o777 == 0o600

def test_delete_session(tmp_path):
    storage = SessionFileStorage(
        tmp_path / "sessions"
    )

    storage_key = uuid4()

    storage.write(storage_key, b"encrypted")
    storage.delete(storage_key)

    assert not storage.get_path(
        storage_key
    ).exists()

def test_missing_session_rejected(tmp_path):
    storage = SessionFileStorage(
        tmp_path / "sessions"
    )

    with pytest.raises(SessionStorageError):
        storage.read(uuid4())

def test_symbolic_link_rejected(tmp_path):
    storage = SessionFileStorage(
        tmp_path / "sessions"
    )

    storage.initialize()

    target = tmp_path / "target"
    target.write_bytes(b"test")

    storage_key = uuid4()

    storage.get_path(storage_key).symlink_to(target)

    with pytest.raises(SessionStorageError):
        storage.read(storage_key)

def test_insecure_directory_rejected(tmp_path):
    root = tmp_path / "sessions"
    root.mkdir()
    root.chmod(0o775)

    storage = SessionFileStorage(root)

    with pytest.raises(SessionStorageError):
        storage.initialize()