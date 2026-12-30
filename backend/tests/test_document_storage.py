import stat

import pytest

import hashlib

from app.collectors.document_acquisition.models import (
    DocumentFormat,
    DocumentStorageError,
)
from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)
from app.collectors.document_acquisition.validation import (
    build_validation_result,
)


def store_pdf(storage, content):
    path = storage.create_temporary_path()

    path.write_bytes(content)

    return storage.store(
        path,
        build_validation_result(DocumentFormat.PDF),
    )


def test_store_document(tmp_path):
    storage = DocumentFileStorage(tmp_path / "documents")

    content = b"%PDF-1.7 test"

    result = store_pdf(
        storage,
        content,
    )

    path = storage.get_path(result.storage_key)

    assert path.read_bytes() == content
    assert result.file_size_bytes == len(content)
    assert len(result.sha256_hash) == 64
    assert result.sha256_hash == (
        hashlib.sha256(content).hexdigest()
    )


def test_duplicate_documents(tmp_path):
    storage = DocumentFileStorage(tmp_path / "documents")

    first = store_pdf(
        storage,
        b"%PDF-1.7 identical",
    )

    second = store_pdf(
        storage,
        b"%PDF-1.7 identical",
    )

    assert first.storage_key == second.storage_key

    files = list((storage.root / "objects").rglob("*.pdf"))

    assert len(files) == 1


def test_private_file_permissions(tmp_path):
    storage = DocumentFileStorage(tmp_path / "documents")

    result = store_pdf(
        storage,
        b"%PDF-1.7 test",
    )

    path = storage.get_path(result.storage_key)

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_invalid_storage_key(tmp_path):
    storage = DocumentFileStorage(tmp_path / "documents")

    with pytest.raises(DocumentStorageError):
        storage.get_path("../../outside.pdf")


def test_insecure_storage_directory(tmp_path):
    root = tmp_path / "documents"

    root.mkdir()
    root.chmod(0o755)

    storage = DocumentFileStorage(root)

    with pytest.raises(DocumentStorageError):
        storage.initialize()

def test_changed_content_produces_new_hash(tmp_path):
    storage = DocumentFileStorage(
        tmp_path/ "documents"
    )

    first = store_pdf(
        storage,
        b"%PDF-1.7 Original specifications",
    )

    second = store_pdf(
        storage,
        b"%PDF-1.7 Revised specifications",
    )

    assert first.sha256_hash != second.sha256_hash
    assert first.storage_key != second.storage_key

    assert storage.get_path(first.storage_key).exists()
    assert storage.get_path(second.storage_key).exists()