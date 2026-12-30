import io
import re
import zipfile
from collections.abc import Iterator
from typing import Any

from docx import Document
from docx.oxml.ns import qn

from knowledgeos_rag.blocks import Block, DocumentError, ParsedDocument
from knowledgeos_rag.parsers.archive import check_archive

PARAGRAPH, TABLE = qn("w:p"), qn("w:tbl")
WRAPPERS = {qn("w:sdt"), qn("w:sdtContent"), qn("w:ins"), qn("w:customXml")}
# Skipped inside a paragraph: its settings, deleted text, and the second copy of a text box.
IGNORED = {
    qn("w:pPr"),
    qn("w:rPr"),
    qn("w:del"),
    "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback",
}


def parse_docx(content: bytes) -> ParsedDocument:
    check_archive(content)
    try:
        document = Document(io.BytesIO(content))
        styles = {style.style_id: style.name or "" for style in document.styles}
        blocks = [_block(element, styles) for element in _elements(document.element.body)]
    except (KeyError, ValueError, AttributeError, SyntaxError, zipfile.BadZipFile) as exc:
        # lxml's XMLSyntaxError is a SyntaxError.
        raise DocumentError("damaged_file") from exc
    return ParsedDocument([block for block in blocks if block])


def _elements(parent: Any) -> Iterator[Any]:
    """Paragraphs and tables in order, including those inside form fields and tracked changes."""
    for child in parent:
        if child.tag in (PARAGRAPH, TABLE):
            yield child
        elif child.tag in WRAPPERS:
            yield from _elements(child)


def _block(element: Any, styles: dict[str, str]) -> Block | None:
    if element.tag == TABLE:
        return Block("table", "\n".join(_rows(element)))
    text = _text(element).strip()
    style = element.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
    name = styles.get(style.get(qn("w:val")), "").lower() if style is not None else ""
    if not text or name.startswith("toc "):
        return None
    if name == "title":
        return Block("heading", text, level=1)
    if heading := re.fullmatch(r"heading (\d)", name):
        return Block("heading", text, level=int(heading[1]))
    if name.startswith("list"):
        return Block("paragraph", f"- {text}")
    return Block("paragraph", text)


def _text(element: Any) -> str:
    parts: list[str] = []
    for child in element:
        if child.tag in IGNORED:
            continue
        if child.tag == qn("w:t"):
            parts.append(child.text or "")
        elif child.tag == qn("w:tab"):
            parts.append("\t")
        elif child.tag in (qn("w:br"), qn("w:cr")):
            parts.append("\n")
        else:
            parts.append(_text(child))
    return "".join(parts)


def _rows(table: Any) -> Iterator[str]:
    for row in table.iter(qn("w:tr")):
        if next(row.iterancestors(TABLE)) is not table:
            continue  # part of a table inside a cell, which is read with that cell
        cells = [
            " ".join(" ".join(_text(p).split()) for p in cell.iter(PARAGRAPH)).strip()
            for cell in row.iterchildren(qn("w:tc"), qn("w:sdt"))
        ]
        if any(cells):
            yield " | ".join(cells)
