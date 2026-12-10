import csv
import io
import zipfile
from pathlib import Path

import olefile

from app.collectors.document_acquisition.models import (
    DocumentFormat,
    DocumentTooLargeError,
    DocumentValidationError,
    UnsupportedDocumentError,
    ValidatedDocument,
)

OLE_SIGNATURE = bytes.fromhex(
    "D0CF11E0A1B11AE1"
)

FORMAT_DETAILS = {
    DocumentFormat.PDF: (
        "application/pdf",
        ".pdf",
    ),
    DocumentFormat.DOC: (
        "application/msword",
        ".doc",
    ),
    DocumentFormat.DOCX: (
        "application/vnd.openxmlformats-"
        "officedocument.wordprocessingml.document",
        ".docx",
    ),
    DocumentFormat.XLS: (
        "application/vnd.ms-excel",
        ".xls",
    ),
    DocumentFormat.XLSX: (
        "application/vnd.openxmlformats-"
        "officedocument.spreadsheetml.sheet",
        ".xlsx",
    ),
    DocumentFormat.CSV: (
        "text/csv",
        ".csv",
    ),
    DocumentFormat.ZIP: (
        "application/zip",
        ".zip",
    ),
}

def build_validation_result(
    document_format: DocumentFormat,
) -> ValidatedDocument:
    mime_type, extension = FORMAT_DETAILS[
        document_format
    ]

    return ValidatedDocument(
        format=document_format,
        mime_type=mime_type,
        extension=extension,
    )

def detect_ole_format(
    path: Path,
) -> DocumentFormat:
    try:
        with olefile.OleFileIO(path) as document:
            if document.exists("WordDocument"):
                return DocumentFormat.DOC

            if (
                document.exists("Workbook")
                or document.exists("Book")
            ):
                return DocumentFormat.XLS
            
    except (OSError, ValueError):
        raise DocumentValidationError(
            "Invalid legacy Office document"
        ) from None

    raise UnsupportedDocumentError(
        "Unsupported OLE document"
    )

def detect_zip_format(
    path: Path,
) -> DocumentFormat:
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())

            if "[Content_Types].xml" in names:
                if (
                    "word/document.xml" in names
                    and "xl/workbook.xml" in names
                ):
                    raise DocumentValidationError(
                        "Ambiguous Office document"
                    )
                
                if "word/document.xml" in names:
                    if any(
                        name.lower().endswith(
                            "vbaproject.bin"
                        )
                        for name in names
                    ):
                        raise UnsupportedDocumentError(
                            "Macro-enables Word document"
                        )
                    
                    return DocumentFormat.DOCX

                if "xl/workbook.xml" in names:
                    if any(
                        name.lower().endswith(
                            "vbsproject.bin"
                        )
                        for name in names
                    ):
                        raise UnsupportedDocumentError(
                            "Macro-enabled spreadsheet"
                        )

                    return DocumentFormat.XLSX

                raise UnsupportedDocumentError(
                    "Unsupported Office package"
                )
            
            return DocumentFormat.ZIP

    except zipfile.BadZipFile:
        raise DocumentValidationError(
            "Invalid ZIP container"
        ) from None

def validate_csv(path: Path) -> None:
    try:
        with path.open("rb") as file:
            sample = file.read(65536)

        if b"\x00" in sample:
            raise DocumentValidationError(
                "CSV contains binary data"
            )

        text = sample.decode("utf-8-sig")

        if not text.strip():
            raise DocumentValidationError(
                "Empty CSV document"
            )
        
        dialect = csv.Sniffer().sniff(
            text,
            delimiters=",;\t",
        )

        reader = csv.reader(
            io.StringIO(text),
            dialect,
        )

        rows = [
            row
            for row in reader
            if row
        ][:20]

        if len(rows) < 2:
            raise DocumentValidationError(
                "Insufficient CSV rows"
            )
        
        column_count = len(rows[0])

        if column_count < 2:
            raise DocumentValidationError(
                "Insufficient CSV columns"
            )
        
        if any(
            len(row) != column_count
            for row in rows
        ):
            raise DocumentValidationError(
                "Inconsistent CSV columns"
            )

    except (UnicodeError, csv.Error):
        raise DocumentValidationError(
            "Invalid CSV document"
        ) from None

def validate_document(
    path: Path,
    *,
    file_name: str,
    max_size_bytes: int,
) -> ValidatedDocument:
    size = path.stat().st_size

    if size == 0:
        raise DocumentValidationError(
            "Document is empty"
        )
    
    if size > max_size_bytes:
        raise DocumentTooLargeError(
            "Document exceeds maximum size"
        )
    
    with path.open("rb") as file:
        header = file.read(4096)

    normalized = header.lstrip(
        b"\xef\xbb\xbf \r\n\t"
    ).lower()

    if normalized.startswith(
        (
            b"<!doctype html",
            b"<html",
            b"<head",
            b"<body",
        )
    ):
        raise DocumentValidationError(
            "HTML response is not a document"
        )
    
    extension = Path(file_name).suffix.lower()

    if header.startswith(b"%PDF-"):
        document_format = DocumentFormat.PDF

    elif header.startswith(OLE_SIGNATURE):
        document_format = detect_ole_format(path)

    elif zipfile.is_zipfile(path):
        document_format = detect_zip_format(path)

    elif extension == ".csv":
        validate_csv(path)
        document_format = DocumentFormat.CSV

    else:
        raise UnsupportedDocumentError(
            "Unrecognized document format"
        )
    
    result = build_validation_result(
        document_format
    )

    supported_extensions = {
        details[1]
        for details in FORMAT_DETAILS.values()
    }

    if (
        extension in supported_extensions
        and extension != result.extension
    ):
        raise DocumentValidationError(
            "Filename and detected format do not match"
        )
    
    return result