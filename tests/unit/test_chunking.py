import pytest
from documents import HANDBOOK_MARKDOWN, budget_xlsx, handbook_pdf
from knowledgeos_rag import chunking
from knowledgeos_rag.blocks import Block, DocumentError, ParsedDocument
from knowledgeos_rag.chunking import CHUNK_MAX, SECTION_MAX, Section, chunk_document
from knowledgeos_rag.parsers import PARSERS, parse
from knowledgeos_rag.tokens import count_tokens

PDF, _, XLSX, _, MARKDOWN = PARSERS


def split(*blocks: Block) -> list[Section]:
    return chunk_document(ParsedDocument(list(blocks)))


def check_limits(sections: list[Section]) -> None:
    for section in sections:
        assert 0 < section.token_count <= SECTION_MAX
        assert section.chunks
        for chunk in section.chunks:
            assert 0 < chunk.token_count <= CHUNK_MAX
            assert chunk.token_count == count_tokens([chunk.content])[0]


def sentences(count: int) -> str:
    return " ".join(
        f"Rule {n} says that staff must follow step {n} every day." for n in range(count)
    )


def test_handbook_keeps_paths_and_pages() -> None:
    sections = chunk_document(parse(PDF, handbook_pdf()))
    check_limits(sections)
    [leave] = [s for s in sections if s.path == ("Leave Policy", "Annual Leave")]
    assert (leave.page_start, leave.page_end) == (2, 2)
    assert leave.chunks[0].heading == "Annual Leave"
    assert leave.embedding_text(leave.chunks[0]).startswith(
        "Leave Policy > Annual Leave\nEmployees"
    )
    assert [s.path for s in sections if s.page_start == 3] == [("Remote Work",)]


def test_long_text_overlaps_and_loses_nothing() -> None:
    text = sentences(600)
    sections = split(Block("heading", "Rules", 1), Block("paragraph", text))
    check_limits(sections)
    assert len(sections) > 1
    assert " ".join(section.content for section in sections) == text
    for section in sections:
        for before, after in zip(section.chunks, section.chunks[1:], strict=False):
            first = after.content.split(". ")[0]
            assert first in before.content  # the overlap
        joined = " ".join(chunk.content for chunk in section.chunks)
        assert all(sentence in joined for sentence in section.content.split(". "))


def test_chunks_never_cross_a_heading() -> None:
    sections = split(
        Block("heading", "A", 1),
        Block("paragraph", "Alpha."),
        Block("heading", "B", 1),
        Block("paragraph", "Beta."),
    )
    assert [(s.path, [c.content for c in s.chunks]) for s in sections] == [
        (("A",), ["Alpha."]),
        (("B",), ["Beta."]),
    ]


def test_a_heading_with_nothing_under_it_is_still_found() -> None:
    sections = split(Block("heading", "Office closed on Friday", 1), Block("heading", "Next", 1))
    assert [s.content for s in sections] == ["Office closed on Friday", "Next"]


def test_a_table_that_fits_stays_whole() -> None:
    table = "Name | Limit\n" + "\n".join(f"City {n} | {n}" for n in range(30))
    sections = split(Block("paragraph", sentences(22)), Block("table", table))
    check_limits(sections)
    assert any(table in chunk.content for chunk in sections[0].chunks)


def test_a_long_table_repeats_its_header_and_names_its_rows() -> None:
    sections = chunk_document(parse(XLSX, budget_xlsx(rows=400)))
    check_limits(sections)
    chunks = [c for s in sections if s.path == ("Marketing",) for c in s.chunks]
    assert len(chunks) > 5
    seen: list[str] = []
    for chunk in chunks:
        assert chunk.content.count("Item | Approved | Cost | Due") == 1
        lines = [line for line in chunk.content.split("\n") if line.startswith("Campaign")]
        first = int(lines[0].split(" ")[1])
        last = int(lines[-1].split(" ")[1])
        start = 1 if chunk is chunks[0] else first + 3  # row 4 holds campaign 1
        assert chunk.heading == f"Marketing (rows {start}-{last + 3})"
        seen += lines
    assert len(seen) == len(set(seen)) == 400


def test_code_is_split_by_line() -> None:
    code = "\n".join(f"value_{n} = compute(value_{n - 1}, {n})" for n in range(200))
    sections = split(Block("code", code))
    check_limits(sections)
    lines = {line for s in sections for c in s.chunks for line in c.content.split("\n")}
    assert lines == set(code.split("\n"))


@pytest.mark.parametrize(
    "text",
    [
        "x" * 20_000,
        "word " * 3_000,
        "\u4e2d\u6587\u6587\u6863\u3002" * 1_000,
        "\U0001f600" * 3_000,
        "a\n" * 3_000,
        "%$#@!^&*" * 1_500,
    ],
    ids=["one word", "no full stops", "Chinese", "emoji", "short lines", "symbols"],
)
@pytest.mark.parametrize("kind", ["paragraph", "table", "code"])
def test_awkward_text_stays_within_limits(text: str, kind: str) -> None:
    check_limits(split(Block(kind, text)))  # type: ignore[arg-type]


def test_a_very_wide_table_stays_within_limits() -> None:
    row = " | ".join(f"Column number {n}" for n in range(300))
    check_limits(split(Block("table", "\n".join([row] * 5))))


def test_markdown_example() -> None:
    sections = chunk_document(parse(MARKDOWN, HANDBOOK_MARKDOWN.encode()))
    check_limits(sections)
    assert [s.path for s in sections] == [
        (),
        ("Leave Policy",),
        ("Leave Policy", "Annual Leave"),
        ("Leave Policy", "Codes"),
    ]
    assert "Years | Days\n1 | 20" in sections[2].content


def test_a_huge_document_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chunking, "MAX_CHUNKS", 3)
    with pytest.raises(DocumentError, match="document_too_long"):
        split(Block("paragraph", sentences(600)))
