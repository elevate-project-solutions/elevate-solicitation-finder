import io
import stat
import time
import zipfile
from dataclasses import replace

import pytest

from app.collectors.archive_extraction.extractor import (
    inspect_members,
    prepare_archive,
    validate_member_path,
)
from app.collectors.archive_extraction.models import (
    ArchiveLimits,
    ArchiveMemberStatus,
    ArchiveRejectedError,
)
from app.collectors.document_acquisition.models import (
    DocumentFormat,
)
from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)

PDF_CONTENT = b"%PDF-1.7\nSynthetic test\n%%EOF"

@pytest.fixture
def storage(tmp_path):
    result = DocumentFileStorage(
        tmp_path / "documents"
    )

    result.initialize()

    return result

@pytest.fixture
def limits():
    return ArchiveLimits()

def create_zip(
    path,
    entries,
    compression=zipfile.ZIP_STORED,
):
    with zipfile.ZipFile(
        path,
        "w",
        compression=compression
    ) as archive:
        for name, content in entries:
            archive.writestr(name, content)

    return path

def test_extracts_pdf_and_csv(
    tmp_path,
    storage,
    limits,
):
    path = create_zip(
        tmp_path / "package.zip",
        [
            ("Scope.pdf", PDF_CONTENT),
            (
                "Pricing/prices.csv",
                b"Item,Price\nConcrete,200\nSteel,300\n",
            ),
        ],
    )

    with prepare_archive(
        path,
        storage,
        limits,
    ) as members:
        assert len(members) == 2

        assert all(
            member.status == ArchiveMemberStatus.STORED
            for member in members
        )

        assert members[0].validation.format == (
            DocumentFormat.PDF
        )

        assert members[1].validation.format == (
            DocumentFormat.CSV
        )

        assert members[0].temporary_path.read_bytes() == (
            PDF_CONTENT
        )

    assert not list(
        (storage.root / "temporary").iterdir()
    )

@pytest.mark.parametrize(
    "name",
    [
        "../outside.pdf",
        "Folder/../../outside.pdf",
        "/absolute.pdf",
        "C:/Windowns/file.pdf",
        r"Folder\file.pdf",
        "Folder//file.pdf",
        "Folder/./file.pdf",
        "Folder/file.pdf\x00.exe",
        "Folder/file.pdf:stream",
    ],
)
def test_rejects_unsafe_paths(
    name,
    limits,
):
    with pytest.raises(ArchiveRejectedError):
        validate_member_path(
            name,
            limits,
        )

def test_rejects_traversal_archive(
    tmp_path,
    storage,
    limits,
):
    path = create_zip(
        tmp_path / "unsafe.zip",
        [
            ("Safe.pdf", PDF_CONTENT),
            ("../outside.pdf", PDF_CONTENT),
        ],
    )

    with pytest.raises(ArchiveRejectedError):
        with prepare_archive(
            path,
            storage,
            limits,
        ):
            pytest.fail(
                "Unsafe archive should not be prepared"
            )

    assert not (tmp_path / "outside.pdf").exists()

    assert not list(
        (storage.root / "temporary").iterdir()
    )

def test_rejects_symlink(
    tmp_path,
    storage,
    limits
):
    path = tmp_path / "symlink.zip"

    entry = zipfile.ZipInfo("linked.pdf")

    entry.create_system = 3

    entry.external_attr = (
        stat.S_IFLNK | 0o777
    ) << 16

    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            entry,
            "synthetic-link-target",
        )

    with pytest.raises(
        ArchiveRejectedError,
        match="Symbolic link",
    ):
        with prepare_archive(
            path,
            storage,
            limits,
        ):
            pytest.fail("Symlink was accepted")

def test_rejects_duplicate_paths(
    tmp_path,
    storage,
    limits,
):
    path = create_zip(
        tmp_path / "duplicate.zip",
        [
            ("Scope.pdf", PDF_CONTENT),
            ("scope.pdf", PDF_CONTENT),
        ],
    )

    with pytest.raises(
        ArchiveRejectedError,
        match="Duplicate",
    ):
        with prepare_archive(
            path,
            storage,
            limits,
        ): 
            pytest.fail("Duplicate path was accepted")

def test_rejects_conflicting_paths(
    tmp_path,
    storage,
    limits,
):
    path = create_zip(
        tmp_path / "conflict.zip",
        [
            ("Folder", b"file"),
            ("Folder/Scope.pdf", PDF_CONTENT),
        ],
    )

    with pytest.raises(
        ArchiveRejectedError,
        match="Conflicting",
    ):
        with prepare_archive(
            path,
            storage,
            limits,
        ):
            pytest.fail("Conflicting path was accepted")

def test_rejects_large_member(
    tmp_path,
    storage,
    limits,
):
    path = create_zip(
        tmp_path / "large.zip",
        [("Scope.pdf", PDF_CONTENT)],
    )

    modified_limits = replace(
        limits,
        max_member_bytes=5,
    )

    with pytest.raises(
        ArchiveRejectedError,
        match="member exceeds size",
    ):
        with prepare_archive(
            path,
            storage,
            modified_limits,
        ):
            pytest.fail("Oversized file was accepted")

def test_rejects_large_total_size(
    tmp_path,
    storage,
    limits,
):
    path = create_zip(
        tmp_path / "total.zip",
        [
            ("Scope.pdf", PDF_CONTENT),
            ("Requirements.pdf", PDF_CONTENT),
        ],
    )

    modified_limits = replace(
        limits,
        max_total_bytes=len(PDF_CONTENT) + 1,
    )

    with pytest.raises(
        ArchiveRejectedError,
        match="Total archive size",
    ):
        with prepare_archive(
            path,
            storage,
            modified_limits,
        ):
            pytest.fail("Archive exceeded total limit")

def test_rejects_excessive_compression(
    tmp_path,
    storage,
    limits,
):
    path = create_zip(
        tmp_path / "compressed.zip",
        [("Scope.pdf", b"X" * 4096)],
        compression=zipfile.ZIP_DEFLATED,
    )

    modified_limits = replace(
        limits,
        max_compression_ratio=2,
    )

    with pytest.raises(
        ArchiveRejectedError,
        match="compression ratio",
    ):
        with prepare_archive(
            path,
            storage,
            modified_limits,
        ):
            pytest.fail("Compression limit was ignored")

def test_rejects_too_many_entries(
    tmp_path,
    storage,
    limits,
):
    path = create_zip(
        tmp_path / "entries.zip",
        [
            ("A.pdf", PDF_CONTENT),
            ("B.pdf", PDF_CONTENT),
        ],
    )

    modified_limits = replace(
        limits,
        max_entries=1,
    )

    with pytest.raises(
        ArchiveRejectedError,
        match="too many entries",
    ):
        with prepare_archive(
            path,
            storage,
            modified_limits,
        ):
            pytest.fail("Entry limit was ignored")

def test_rejects_encrypted_member(
    monkeypatch,
    tmp_path,
    limits,
):
    path = create_zip(
        tmp_path / "encrypted.zip",
        [("Scope.pdf", PDF_CONTENT)],
    )

    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()

        entries[0].flag_bits |= 0x1

        monkeypatch.setattr(
            archive,
            "infolist",
            lambda: entries,
        )

        with pytest.raises(
            ArchiveRejectedError,
            match="Encrypted",
        ):
            inspect_members(
                archive,
                limits,
                time.monotonic() + 10,
            )

def test_skips_unsupported_and_nested_files(
    tmp_path,
    storage,
    limits,
):
    nested = io.BytesIO()

    with zipfile.ZipFile(nested, "w") as archive:
        archive.writestr(
            "Nested.pdf",
            PDF_CONTENT,
        )

    path = create_zip(
        tmp_path / "mixed.zip",
        [
            ("Scope.pdf", PDF_CONTENT),
            ("program.exe", b"Unsupported"),
            ("Nested.zip", nested.getvalue()),
        ],
    )

    with prepare_archive(
        path,
        storage,
        limits,
    ) as members:
        statuses = {
            member.member_path: member.status
            for member in members
        }

        assert statuses == {
            "Scope.pdf": ArchiveMemberStatus.STORED,
            "program.exe": ArchiveMemberStatus.UNSUPPORTED,
            "Nested.zip": ArchiveMemberStatus.NESTED_ARCHIVE,
        }

def test_rejects_corrupt_zip(
    tmp_path,
    storage,
    limits,
):
    path = tmp_path / "corrupt.zip"

    path.write_bytes(b"Not a ZIP archive")

    with pytest.raises(ArchiveRejectedError):
        with prepare_archive(
            path,
            storage,
            limits,
        ):
            pytest.fail("Corrupt archive was accepted")

def test_corrupt_member_cleans_up(
    tmp_path,
    storage,
    limits,
):
    path = create_zip(
        tmp_path / "bad-crc.zip",
        [
            ("Safe.pdf", PDF_CONTENT),
            (
                "Corrupt.pdf",
                b"%PDF-1.7\nORIGINAL-CONTENT",
            ),
        ],
    )

    data = path.read_bytes()

    path.write_bytes(
        data.replace(
            b"ORIGINAL-CONTENT",
            b"MODIFIED-CONTENT",
            1,
        )
    )

    with pytest.raises(ArchiveRejectedError):
        with prepare_archive(
            path,
            storage,
            limits,
        ):
            pytest.fail(
                "Corrupt member was accepted"
            )

    assert not list(
        (storage.root / "temporary").iterdir()
    )

def test_preserves_office_document(
    tmp_path,
    storage,
    limits,
):
    word_file = io.BytesIO()

    with zipfile.ZipFile(word_file, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            "<Types/>",
        )

        archive.writestr(
            "word/document.xml",
            "<document/>",
        )

    path = create_zip(
        tmp_path / "package.zip",
        [
            (
                "Requirements.docx",
                word_file.getvalue(),
            )
        ],
    )

    with prepare_archive(
        path,
        storage,
        limits,
    ) as members:
        assert len(members) == 1

        assert members[0].validation.format == (
            DocumentFormat.DOCX
        )

def test_invalid_document_is_skipped(
    tmp_path,
    storage,
    limits,
):
    path = create_zip(
        tmp_path / "invalid.zip",
        [
            ("Scope.pdf", PDF_CONTENT),
            ("Fake.pdf", b"<html>Login required</html>"),
        ],
    )

    with prepare_archive(
        path,
        storage,
        limits,
    ) as members:
        assert members[0].status == (
            ArchiveMemberStatus.STORED
        )

        assert members[1].status == (
            ArchiveMemberStatus.INVALID
        )