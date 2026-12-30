import io
import zipfile
from datetime import date, datetime, time
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from knowledgeos_rag.blocks import Block, DocumentError, ParsedDocument
from knowledgeos_rag.parsers.archive import check_archive


def parse_xlsx(content: bytes) -> ParsedDocument:
    """Each visible sheet becomes a section. Formulas give the result Excel last saved."""
    check_archive(content)
    blocks: list[Block] = []
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        for sheet in workbook.worksheets:
            if sheet.sheet_state != "visible":
                continue
            sheet.reset_dimensions()  # the size a file claims is often wrong
            rows = [
                (number, cells)
                for number, values in enumerate(sheet.iter_rows(values_only=True), start=1)
                if any(cells := [_format(value) for value in values])
            ]
            if rows:
                blocks += [Block("heading", sheet.title, level=1), *_sheet(rows)]
    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        IndexError,
        SyntaxError,
        InvalidFileException,
        zipfile.BadZipFile,
    ) as exc:
        raise DocumentError("damaged_file") from exc
    return ParsedDocument(blocks)


def _sheet(rows: list[tuple[int, list[str]]]) -> list[Block]:
    """Titles and notes above the table stay text, so that the real header is the first row."""
    start = next((i for i, (_, cells) in enumerate(rows) if sum(map(bool, cells)) > 1), len(rows))
    blocks = [
        Block("paragraph", next(filter(None, cells)), rows=(number,))
        for number, cells in rows[:start]
    ]
    if table := rows[start:]:
        blocks.append(
            Block(
                "table",
                "\n".join(" | ".join(_trim(cells)) for _, cells in table),
                rows=tuple(number for number, _ in table),
            )
        )
    return blocks


def _trim(cells: list[str]) -> list[str]:
    while cells and not cells[-1]:
        cells.pop()
    return cells


def _format(value: Any) -> str:
    match value:
        case None:
            return ""
        case bool():
            return "TRUE" if value else "FALSE"
        case float():
            return f"{value:.10g}" if abs(value) < 1e10 else f"{value:.2f}"
        case datetime() if value.time() == time():
            return value.date().isoformat()
        case datetime():
            return value.isoformat(sep=" ", timespec="minutes")
        case date():
            return value.isoformat()
    return " ".join(str(value).split())  # one line per row, whatever is in the cell
