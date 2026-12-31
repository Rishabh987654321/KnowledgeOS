"""Splits a document into parent sections, and those into the small chunks that are searched."""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace

from knowledgeos_rag.blocks import Block, DocumentError, ParsedDocument
from knowledgeos_rag.tokens import count_tokens

SECTION_MAX = 1500
CHUNK_TARGET = 350
CHUNK_MAX = 400
OVERLAP = 42  # about 12% of a chunk
HEADER_MAX = 120  # a wider table header isn't repeated, or it would crowd out the rows
HEADING_CHARS = 200
MAX_CHUNKS = 3000  # about a million tokens, a tenth of the free daily quota

# The last part covers Chinese and Japanese, which put no space after a sentence.
SENTENCE_END = re.compile("(\\n+|(?<=[.!?])[ \\t]+|(?<=[\u3002\uff01\uff1f]))")


@dataclass(frozen=True)
class Chunk:
    heading: str | None
    content: str
    token_count: int
    page_start: int | None
    page_end: int | None


@dataclass(frozen=True)
class Section:
    path: tuple[str, ...]
    content: str
    token_count: int
    page_start: int | None
    page_end: int | None
    chunks: list[Chunk]

    def embedding_text(self, chunk: Chunk) -> str:
        return "\n".join(filter(None, (" > ".join(self.path), chunk.content)))


@dataclass(frozen=True)
class Unit:
    """The smallest piece that is never cut: a sentence, a table row or a line of code."""

    text: str
    tokens: int
    before: str  # what separates it from the unit before it
    block: int
    kind: str
    page: int | None
    row: int | None = None
    header: str = ""
    header_tokens: int = 0


@dataclass
class _Draft:
    path: tuple[str, ...]
    blocks: list[Block] = field(default_factory=list)


def chunk_document(document: ParsedDocument) -> list[Section]:
    sections: list[Section] = []
    chunks = 0
    for draft in _by_heading(document.blocks):
        for units in _pack(_units(draft.blocks), SECTION_MAX, SECTION_MAX, overlap=0):
            sections.append(_section(draft.path, units))
            chunks += len(sections[-1].chunks)
            if chunks > MAX_CHUNKS:  # checked on the way, because the rest could take minutes
                raise DocumentError("document_too_long")
    if not sections:
        raise DocumentError("empty_document")
    return sections


def _by_heading(blocks: list[Block]) -> Iterator[_Draft]:
    stack: list[tuple[int, str]] = []
    draft = _Draft(())
    for index, block in enumerate(blocks):
        if block.kind != "heading":
            draft.blocks.append(block)
            continue
        if draft.blocks:
            yield draft
        stack = [entry for entry in stack if entry[0] < block.level]
        stack.append((block.level, " ".join(block.text.split())[:HEADING_CHARS]))
        draft = _Draft(tuple(text for _, text in stack))
        following = blocks[index + 1] if index + 1 < len(blocks) else None
        if following is None or (following.kind == "heading" and following.level <= block.level):
            # Nothing comes under it, so its own words are the content.
            draft.blocks.append(replace(block, kind="paragraph"))
    if draft.blocks:
        yield draft


def _units(blocks: list[Block]) -> list[Unit]:
    units: list[Unit] = []
    for number, block in enumerate(blocks):
        if block.kind in ("table", "code"):
            pieces = [("\n", line) for line in block.text.split("\n")]
        else:
            parts = SENTENCE_END.split(block.text)
            separators = ["", *(part[:2] if "\n" in part else part[:1] for part in parts[1::2])]
            pieces = [(s, t) for s, t in zip(separators, parts[::2], strict=True) if t.strip()]
        counts = count_tokens([text for _, text in pieces])
        rows = block.rows if len(block.rows) == len(pieces) else (None,) * len(pieces)
        header, header_tokens = "", 0
        if block.kind == "table" and len(pieces) > 1 and counts[0] <= HEADER_MAX:
            header, header_tokens = pieces[0][1], counts[0]
        for position, ((before, text), tokens, row) in enumerate(
            zip(pieces, counts, rows, strict=True)
        ):
            unit = Unit(
                text=text,
                tokens=tokens,
                before="\n\n" if position == 0 else before,
                block=number,
                kind=block.kind,
                page=block.page,
                row=row,
                header=header if position else "",
                header_tokens=header_tokens if position else 0,
            )
            if tokens + unit.header_tokens <= CHUNK_TARGET:
                units.append(unit)
            else:
                units += _split_long(unit)
    return units


def _split_long(unit: Unit) -> Iterator[Unit]:
    """A sentence or row too long for one chunk is cut between words, or anywhere if it has none."""
    limit = CHUNK_TARGET - unit.header_tokens
    words = re.findall(r"\S+\s*", unit.text)
    longest = 200  # characters, so even one endless "word" stays far below the limit
    words = [word[i : i + longest] for word in words for i in range(0, len(word), longest)]
    piece, tokens, before = "", 0, unit.before
    for word, count in zip(words, count_tokens(words), strict=True):
        if piece and tokens + count > limit:
            yield replace(unit, text=piece.rstrip(), tokens=tokens, before=before)
            piece, tokens, before = "", 0, " "
        piece, tokens = piece + word, tokens + count
    if piece.strip():
        yield replace(unit, text=piece.rstrip(), tokens=tokens, before=before)


def _pack(units: list[Unit], target: int, limit: int, *, overlap: int) -> Iterator[list[Unit]]:
    """Fills groups up to `target`. A whole table or code block may stretch one to `limit`."""
    totals: dict[int, int] = {}
    for unit in units:
        totals[unit.block] = totals.get(unit.block, 0) + unit.tokens
    group: list[Unit] = []
    size = 0
    allowed = target
    for unit in units:
        starts_block = not group or group[-1].block != unit.block
        whole = totals[unit.block]
        # A row needs its header again whenever it isn't directly under it.
        cost = unit.tokens + (unit.header_tokens if starts_block else 0)
        if starts_block and unit.kind in ("table", "code") and not unit.header:
            if whole <= limit and size + whole > limit and group:
                yield group
                group, size = [], 0
            allowed = limit if size + whole <= limit else target
        elif starts_block:
            allowed = target
        if group and size + cost > allowed:
            yield group
            group = _tail(group, overlap) if unit.kind == "paragraph" else []
            size = sum(kept.tokens for kept in group)
            if group and size + unit.tokens > target:
                group, size = [], 0
            cost = unit.tokens + unit.header_tokens
            allowed = target
        group.append(unit)
        size += cost
    if group:
        yield group


def _tail(group: list[Unit], tokens: int) -> list[Unit]:
    kept: list[Unit] = []
    for unit in reversed(group):
        tokens -= unit.tokens
        if tokens < 0 or unit.kind != "paragraph":
            break
        kept.insert(0, unit)
    return kept if len(kept) < len(group) else []


def _render(units: list[Unit]) -> str:
    parts: list[str] = []
    previous: Unit | None = None
    for unit in units:
        new_block = previous is None or previous.block != unit.block
        if new_block and unit.header:
            parts.append(f"\n\n{unit.header}\n{unit.text}")
        else:
            parts.append(("\n\n" if new_block else unit.before) + unit.text)
        previous = unit
    return "".join(parts).strip("\n")


def _pages(units: list[Unit]) -> tuple[int | None, int | None]:
    pages = [unit.page for unit in units if unit.page is not None]
    return (min(pages), max(pages)) if pages else (None, None)


def _section(path: tuple[str, ...], units: list[Unit]) -> Section:
    groups = list(_pack(units, CHUNK_TARGET, CHUNK_MAX, overlap=OVERLAP))
    texts = [_render(group) for group in groups]
    content = _render(units)
    counts = count_tokens([content, *texts])
    chunks = [
        Chunk(_heading(path, group), text, tokens, *_pages(group))
        for group, text, tokens in zip(groups, texts, counts[1:], strict=True)
    ]
    return Section(path, content, counts[0], *_pages(units), chunks)


def _heading(path: tuple[str, ...], units: list[Unit]) -> str | None:
    """The nearest heading. For a spreadsheet, also the rows, because those are what is cited."""
    heading = path[-1] if path else None
    rows = [unit.row for unit in units if unit.row is not None]
    if heading and rows:
        span = f"row {rows[0]}" if rows[0] == rows[-1] else f"rows {rows[0]}-{rows[-1]}"
        return f"{heading} ({span})"
    return heading
