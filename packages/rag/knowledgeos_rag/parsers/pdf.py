import statistics
from dataclasses import dataclass

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from knowledgeos_rag.blocks import Block, DocumentError, ParsedDocument

HEADING_RATIO = 1.15  # how much taller than body text a heading is
HEADING_MAX_CHARS = 150
HEADING_LEVELS = 3
# Fewer characters a page than this, on pages with pictures, means a scan.
SCANNED_CHARS_PER_PAGE = 25
# How PDFium reports a word split across two lines.
HYPHENS = ("\ufffe", "\x02")


@dataclass
class Line:
    text: str
    page: int
    height: float
    top: float


def parse_pdf(content: bytes) -> ParsedDocument:
    try:
        document = pdfium.PdfDocument(content)
    except pdfium.PdfiumError as exc:
        encrypted = exc.err_code in (raw.FPDF_ERR_PASSWORD, raw.FPDF_ERR_SECURITY)
        raise DocumentError("encrypted_file" if encrypted else "damaged_file") from exc
    pages = len(document)
    lines: list[Line] = []
    has_images = False
    for index in range(pages):
        try:
            page = document[index]
            lines += _lines(page.get_textpage(), index + 1)
        except pdfium.PdfiumError as exc:
            raise DocumentError("damaged_file") from exc
        images = page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3)
        has_images = has_images or next(iter(images), None) is not None
    characters = sum(len(line.text) for line in lines)
    if not characters or (has_images and characters < SCANNED_CHARS_PER_PAGE * pages):
        raise DocumentError("scanned_pdf_unsupported")
    return ParsedDocument(_blocks(lines), page_count=pages)


def _lines(page: pdfium.PdfTextPage, number: int) -> list[Line]:
    """Lines in reading order. A line's height is the tallest usual size among its characters."""
    lines: list[Line] = []
    characters: list[str] = []
    boxes: list[tuple[float, float]] = []

    def finish() -> None:
        text = "".join(characters).strip()
        if text and boxes:
            height = statistics.median(top - bottom for bottom, top in boxes)
            lines.append(Line(text, number, height, boxes[0][1]))
        characters.clear()
        boxes.clear()

    for index in range(page.count_chars()):
        character = chr(raw.FPDFText_GetUnicode(page, index))
        if character in "\r\n":
            finish()
            continue
        characters.append(character)
        # Eight characters are plenty to judge a line by, and reading boxes is slow.
        if not character.isspace() and len(boxes) < 8:
            _, bottom, _, top = page.get_charbox(index, loose=True)
            boxes.append((bottom, top))
        if character in HYPHENS:
            finish()
    finish()
    return lines


def _blocks(lines: list[Line]) -> list[Block]:
    body = _body_height(lines)
    heights = {round(line.height, 1) for line in lines if _is_heading(line, body)}
    levels = {
        height: min(level, HEADING_LEVELS)
        for level, height in enumerate(sorted(heights, reverse=True), start=1)
    }
    blocks: list[Block] = []
    previous: Line | None = None
    for line in lines:
        heading = _is_heading(line, body)
        level = levels[round(line.height, 1)] if heading else 0
        last = blocks[-1] if blocks else None
        if (
            last
            and previous
            and last.page == line.page
            and last.level == level
            and 0 < previous.top - line.top < line.height * 1.6
        ):
            blocks[-1] = Block(last.kind, _join(last.text, line.text), level, last.page)
        else:
            blocks.append(Block("heading" if heading else "paragraph", line.text, level, line.page))
        previous = line
    return [
        Block(block.kind, block.text.rstrip("".join(HYPHENS)), block.level, block.page)
        for block in blocks
    ]


def _join(text: str, more: str) -> str:
    return text[:-1] + more if text.endswith(HYPHENS) else f"{text} {more}"


def _body_height(lines: list[Line]) -> float:
    """The height most of the text has."""
    characters: dict[float, int] = {}
    for line in lines:
        height = round(line.height, 1)
        characters[height] = characters.get(height, 0) + len(line.text)
    return max(characters, key=lambda height: characters[height])


def _is_heading(line: Line, body: float) -> bool:
    return (
        round(line.height, 1) >= body * HEADING_RATIO
        and len(line.text) <= HEADING_MAX_CHARS
        and any(character.isalpha() for character in line.text)
    )
