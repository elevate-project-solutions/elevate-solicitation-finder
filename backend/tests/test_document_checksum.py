import hashlib

from app.collectors.document_acquisition.checksum import (
    calculate_sha256,
)


def test_calculate_sha256(tmp_path):
    path = tmp_path / "document.pdf"

    content = b"test document"

    path.write_bytes(content)

    assert calculate_sha256(path) == (
        hashlib.sha256(content).hexdigest()
    )

def test_identical_files_have_some_checksum(
    tmp_path,
):
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"

    first.write_bytes(b"same content")
    second.write_bytes(b"same content")

    assert calculate_sha256(first) == (
        calculate_sha256(second)
    )

def test_different_files_have_different_checksums(
    tmp_path,
):
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"

    first.write_bytes(b"first version")
    second.write_bytes(b"second version")

    assert calculate_sha256(first) != (
        calculate_sha256(second)
    )