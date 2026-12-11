import zipfile

import pytest

from app.collectors.document_acquisition.models import (
    DocumentFormat,
    DocumentTooLargeError,
    DocumentValidationError,
    UnsupportedDocumentError,
)
from app.collectors.document_acquisition.validation import (
    validate_document,
)

MAX_SIZE = 1024 * 1024

def validate(path):
    return validate_document(
        path,
        file_name=path.name,
        max_size_bytes=MAX_SIZE,
    )

def test_pdf(tmp_path):
    path = tmp_path / "document.pdf"

    path.write_bytes(
        b"%PDF-1.7\nSynthetic test\n%%EOF"
    )

    assert validate(path).format == (
        DocumentFormat.PDF
    )

def test_docx(tmp_path):
    path = tmp_path / "document.docx"

    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            "<Types/>",
        )

        archive.writestr(
            "word/document.xml",
            "<document/>",
        )

    assert validate(path).format == (
        DocumentFormat.DOCX
    )

def test_xlsx(tmp_path):
    path = tmp_path / "pricing.xlsx"

    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            "<Types/>",
        )

        archive.writestr(
            "xl/workbook.xml",
            "<workbook/>",
        )

    assert validate(path).format == (
        DocumentFormat.XLSX
    )

def test_zip(tmp_path):
    path = tmp_path / "documents.zip"

    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "instructions.txt",
            "Test instructions",
        )

    assert validate(path).format == (
        DocumentFormat.ZIP
    )

def test_csv(tmp_path):
    path = tmp_path / "pricing.csv"

    path.write_text(
        "Item,Quantity,Price\n"
        "Concrete,10,100\n"
        "Steel,20,200\n"
    )

    assert validate(path).format == (
        DocumentFormat.CSV
    )

def test_empty_document(tmp_path):
    path = tmp_path / "empty.pdf"
    path.touch()

    with pytest.raises(
        DocumentValidationError
    ):
        validate(path)

def test_html_disguised_as_pdf(tmp_path):
    path = tmp_path / "document.pdf"

    path.write_bytes(
        b"<html>Login required</html>"
    )

    with pytest.raises(
        DocumentValidationError
    ):
        validate(path)

def test_extension_mismatch(tmp_path):
    path = tmp_path / "document.xlsx"

    path.write_bytes(
        b"%PDF-1.7\nSynthetic test"
    )

    with pytest.raises(
        DocumentValidationError
    ):
        validate(path)

def test_unsupported_document(tmp_path):
    path = tmp_path / "document.exe"

    path.write_bytes(
        b"MZ unsupported executable"
    )

    with pytest.raises(
        UnsupportedDocumentError
    ):
        validate(path)

def test_document_size_limit(tmp_path):
    path = tmp_path / "document.pdf"

    path.write_bytes(
        b"%PDF-1.7\n"
        + b"x" * 100
    )

    with pytest.raises(
        DocumentTooLargeError
    ):
        validate_document(
            path,
            file_name=path.name,
            max_size_bytes=10,
        )

def test_macro_enables_office_file(tmp_path):
    path = tmp_path / "document.docx"

    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "[Content_types].xml",
            "<Types/>",
        )

        archive.writestr(
            "word/document.xml",
            "<document/>",
        )

        archive.writestr(
            "word/vbaProject.bin",
            b"synthetic macro",
        )

    with pytest.raises(
        UnsupportedDocumentError
    ):
        validate(path)

def test_zip_is_not_extracted(tmp_path):
    path = tmp_path / "documents.zip"

    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "../outside.txt",
            "synthetic traversal test",
        )

    assert validate(path).format == (
        DocumentFormat.ZIP
    )

    assert not (
        tmp_path.parent / "outside.txt"
    ).exists()