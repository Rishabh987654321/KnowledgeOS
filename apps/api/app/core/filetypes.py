"""Which files are accepted, judged by their content and not by what the browser says."""

import io
import zipfile
from pathlib import PurePosixPath

TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
}

# Office files are zip archives. The main part inside tells a document from a spreadsheet.
OFFICE_PARTS = {
    TYPES[".docx"]: "word/document.xml",
    TYPES[".xlsx"]: "xl/workbook.xml",
}


def type_from_name(filename: str) -> str | None:
    return TYPES.get(PurePosixPath(filename).suffix.lower())


def content_matches(mime_type: str, content: bytes) -> bool:
    if mime_type == TYPES[".pdf"]:
        return content.startswith(b"%PDF-")
    if mime_type in OFFICE_PARTS:
        return _is_office(content, OFFICE_PARTS[mime_type])
    return _is_text(content)


def _is_office(content: bytes, main_part: str) -> bool:
    if not content.startswith(b"PK\x03\x04"):
        return False
    try:
        # Reads only the list of names. Nothing is unpacked, so a zip bomb can't go off here.
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile, ValueError, NotImplementedError:
        return False
    return {"[Content_Types].xml", main_part} <= names


def _is_text(content: bytes) -> bool:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            content.decode("utf-16")
        except UnicodeDecodeError:
            return False
        return True
    # Older encodings are fine: the parser detects them. Real text has no control bytes.
    control = set(range(32)) - {7, 8, 9, 10, 12, 13, 27}
    return not control & set(content)
