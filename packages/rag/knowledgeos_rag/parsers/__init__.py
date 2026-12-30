"""Turns a file into blocks. Runs in its own process: see `sandbox.py`."""

from collections.abc import Callable

from knowledgeos_rag.blocks import Block, DocumentError, ParsedDocument
from knowledgeos_rag.parsers.docx import parse_docx
from knowledgeos_rag.parsers.pdf import parse_pdf
from knowledgeos_rag.parsers.text import parse_markdown, parse_text
from knowledgeos_rag.parsers.xlsx import parse_xlsx

OFFICE = "application/vnd.openxmlformats-officedocument"
PARSERS: dict[str, Callable[[bytes], ParsedDocument]] = {
    "application/pdf": parse_pdf,
    f"{OFFICE}.wordprocessingml.document": parse_docx,
    f"{OFFICE}.spreadsheetml.sheet": parse_xlsx,
    "text/plain": parse_text,
    "text/markdown": parse_markdown,
}


def parse(mime_type: str, content: bytes) -> ParsedDocument:
    parsed = PARSERS[mime_type](content)
    blocks = [_clean(block) for block in parsed.blocks]
    blocks = [block for block in blocks if block.text.strip()]
    if not blocks:
        raise DocumentError("empty_document")
    return ParsedDocument(blocks=blocks, page_count=parsed.page_count)


def _clean(block: Block) -> Block:
    """PostgreSQL can't store NUL or half of a surrogate pair, and both turn up in real files."""
    text = block.text.replace("\x00", "").encode("utf-8", "ignore").decode()
    return Block(block.kind, text, block.level, block.page, block.rows)
