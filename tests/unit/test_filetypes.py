import io
import zipfile

import pytest
from app.core.filetypes import TYPES, content_matches, type_from_name
from app.schemas.documents import clean_filename


def archive(*names: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as file:
        for name in names:
            file.writestr(name, "x")
    return buffer.getvalue()


DOCX = archive("[Content_Types].xml", "word/document.xml")
XLSX = archive("[Content_Types].xml", "xl/workbook.xml")
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


@pytest.mark.parametrize(
    ("extension", "content", "accepted"),
    [
        (".pdf", b"%PDF-1.7 x", True),
        (".pdf", b"<html>%PDF-</html>", False),
        (".pdf", DOCX, False),
        (".docx", DOCX, True),
        (".docx", XLSX, False),
        (".docx", archive("evil.exe"), False),
        (".xlsx", XLSX, True),
        (".xlsx", DOCX, False),
        (".xlsx", archive("xl/workbook.xml"), False),
        (".xlsx", b"a,b\n1,2", False),
        (".docx", b"PK\x03\x04 broken", False),
        (".docx", b"%PDF-1.7", False),
        (".txt", "naïve café ✓".encode(), True),
        (".txt", "caf\u00e9".encode("latin-1"), True),
        (".txt", "hello".encode("utf-16"), True),
        (".txt", b"\xff\xfe\x00", False),
        (".txt", PNG, False),
        (".md", b"# Title\n", True),
        (".md", b"MZ\x90\x00\x03", False),
    ],
)
def test_content_must_match_the_type(extension: str, content: bytes, accepted: bool) -> None:
    assert content_matches(TYPES[extension], content) is accepted


@pytest.mark.parametrize(
    "name", ["a.exe", "a.pdf.exe", "a", "pdf", "a.html", "a.svg", "a.doc", "a.xls", "a.xlsm"]
)
def test_other_extensions_are_refused(name: str) -> None:
    assert type_from_name(name) is None


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("Report.PDF", "Report.PDF"),
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\Users\\me\\a.docx", "a.docx"),
        ("a\r\nSet-Cookie: x.txt", "aSet-Cookie: x.txt"),
        ("safe\u202efdp.txt", "safefdp.txt"),
        ("résumé 1.pdf", "résumé 1.pdf"),
    ],
)
def test_filenames_are_cleaned(given: str, shown: str) -> None:
    assert clean_filename(given) == shown


@pytest.mark.parametrize("name", ["/", "..", "\u200b", "...", "a/.."])
def test_empty_names_are_refused(name: str) -> None:
    with pytest.raises(ValueError, match="needs a name"):
        clean_filename(name)
