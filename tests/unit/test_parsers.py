import asyncio
import io
import time
import zipfile

import pytest
from documents import (
    HANDBOOK_MARKDOWN,
    budget_xlsx,
    handbook_pdf,
    policy_docx,
    scanned_pdf,
    zip_bomb,
)
from knowledgeos_rag.blocks import Block, DocumentError, ParsedDocument
from knowledgeos_rag.parsers import PARSERS, parse
from knowledgeos_rag.sandbox import parse_safely

PDF, DOCX, XLSX, TXT, MARKDOWN = PARSERS


def test_every_accepted_upload_type_has_a_parser() -> None:
    from app.core.filetypes import TYPES

    assert set(TYPES.values()) == set(PARSERS)


def test_pdf_keeps_pages_and_headings() -> None:
    parsed = parse(PDF, handbook_pdf())
    assert parsed.page_count == 3
    headings = [(b.text, b.level, b.page) for b in parsed.blocks if b.kind == "heading"]
    assert headings == [
        ("Employee Handbook", 1, 1),
        ("Leave Policy", 1, 2),
        ("Annual Leave", 2, 2),
        ("Sick Leave", 2, 2),
        ("Remote Work", 1, 3),
    ]
    [leave] = [b for b in parsed.blocks if "twenty working days" in b.text]
    assert leave == Block(
        "paragraph", "Employees receive twenty working days of annual leave each year.", page=2
    )
    # Lines of one paragraph are joined again.
    assert any(b.text.count("Managers approve requests") == 5 for b in parsed.blocks)


def test_docx_keeps_headings_lists_and_tables() -> None:
    assert parse(DOCX, policy_docx()).blocks == [
        Block("heading", "Travel Policy", level=1),
        Block("paragraph", "This policy applies to all staff."),
        Block("heading", "Expenses", level=1),
        Block("paragraph", "- Keep every receipt."),
        Block("table", "City | Daily limit\nLondon | 90\nParis | 85"),
        Block("heading", "Flights", level=2),
        Block("paragraph", "Book economy class for flights under six hours."),
    ]


def test_docx_reads_tracked_insertions_but_not_deletions() -> None:
    source = io.BytesIO(policy_docx())
    changed = io.BytesIO()
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(changed, "w") as new:
        for name in old.namelist():
            content = old.read(name)
            if name == "word/document.xml":
                content = content.replace(
                    b"<w:r><w:t>This policy applies to all staff.</w:t></w:r>",
                    b"<w:del><w:r><w:delText>Old rule.</w:delText></w:r></w:del>"
                    b"<w:ins><w:r><w:t>New rule.</w:t></w:r></w:ins>",
                )
            new.writestr(name, content)
    texts = [block.text for block in parse(DOCX, changed.getvalue()).blocks]
    assert "New rule." in texts
    assert not any("Old rule" in text for text in texts)


def test_xlsx_keeps_sheets_and_row_numbers() -> None:
    assert parse(XLSX, budget_xlsx()).blocks == [
        Block("heading", "Marketing", level=1),
        Block("paragraph", "Budget 2026", rows=(1,)),
        Block(
            "table",
            "Item | Approved | Cost | Due\n"
            "Campaign 1 | TRUE | 1250.5 | 2026-03-01\n"
            "Campaign 2 | TRUE | 1251.5 | 2026-03-01\n"
            "Campaign 3 | TRUE | 1252.5 | 2026-03-01",
            rows=(3, 4, 5, 6),
        ),
        Block("heading", "Notes", level=1),
        Block("paragraph", "Prices exclude tax.", rows=(1,)),
    ]


def test_markdown_structure() -> None:
    assert parse(MARKDOWN, HANDBOOK_MARKDOWN.encode()).blocks == [
        Block("paragraph", "owner: People team"),
        Block("heading", "Leave Policy", level=1),
        Block("paragraph", "Everyone can take leave."),
        Block("heading", "Annual Leave", level=2),
        Block("paragraph", "Employees receive twenty days.\nAsk your manager first."),
        Block("paragraph", "- Book early\n- Tell your team"),
        Block("table", "Years | Days\n1 | 20\n5 | 25"),
        Block("heading", "Codes", level=2),
        Block("code", "LEAVE-20\n\nLEAVE-25"),
    ]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_text_encodings(encoding: str) -> None:
    text = "Café résumé policy for all employees.\r\n\r\nNaïve façade: déjà vu, señor."
    blocks = parse(TXT, text.encode(encoding)).blocks
    assert [b.text for b in blocks] == text.split("\r\n\r\n")


@pytest.mark.parametrize(
    ("encoding", "text"),
    [
        (
            "cp1251",
            "Сотрудники получают двадцать дней отпуска каждый год. Заявление подаётся.",
        ),
        (
            "iso8859_2",
            "Pracownicy otrzymują dwadzieścia dni urlopu rocznie. Wniosek składa się u szefa.",
        ),
        ("shift_jis", "従業員は毎年二十日の有給休暇を取得できます。申請は上司に提出してください。"),
        ("cp1252", "Größe und Maße müssen für jede Prüfung überprüft werden."),
    ],
)
def test_older_encodings_are_detected(encoding: str, text: str) -> None:
    assert [b.text for b in parse(TXT, text.encode(encoding)).blocks] == [text]


def test_characters_the_database_refuses_are_removed() -> None:
    assert parse(TXT, b"a\x00b").blocks == [Block("paragraph", "ab")]


@pytest.mark.parametrize(
    ("mime_type", "content", "code"),
    [
        (PDF, b"%PDF-1.7\nhello", "damaged_file"),
        (PDF, handbook_pdf()[:900], "damaged_file"),
        (PDF, handbook_pdf(password="x"), "encrypted_file"),
        (PDF, scanned_pdf(), "scanned_pdf_unsupported"),
        (DOCX, b"PK\x03\x04 broken", "damaged_file"),
        (DOCX, zip_bomb("word/document.xml"), "file_too_complex"),
        (XLSX, zip_bomb("xl/workbook.xml"), "file_too_complex"),
        (XLSX, policy_docx(), "damaged_file"),
        (TXT, b" \n\n ", "empty_document"),
        (MARKDOWN, b"---\n", "empty_document"),
    ],
)
async def test_unusable_files_give_a_clear_code(mime_type: str, content: bytes, code: str) -> None:
    with pytest.raises(DocumentError) as error:
        await parse_safely(mime_type, content)
    assert error.value.code == code


async def test_the_result_survives_the_trip_between_processes() -> None:
    content = budget_xlsx()
    parsed = await parse_safely(XLSX, content)
    assert parsed == parse(XLSX, content) == ParsedDocument.from_json(parsed.to_json())


async def test_a_slow_or_greedy_file_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    big = b"word " * 2_000_000
    started = time.monotonic()
    with pytest.raises(DocumentError, match="parse_timeout"):
        await parse_safely(TXT, big, timeout=0.05)
    assert time.monotonic() - started < 5
    with pytest.raises(DocumentError, match="file_too_complex"):
        await parse_safely(TXT, big, memory_bytes=10 * 1024 * 1024)


async def test_the_parsing_process_gets_no_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}
    real = asyncio.create_subprocess_exec

    async def spy(*args: str, **kwargs: object) -> asyncio.subprocess.Process:
        seen.update(kwargs)
        return await real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "hunter2")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    await parse_safely(TXT, b"hello")
    assert seen["env"] == {}


async def test_a_big_worker_does_not_use_up_the_parsers_memory_limit() -> None:
    """On Linux a new process inherits the peak memory figure of the one that started it."""
    limit = 256 * 1024 * 1024
    ballast = b"x" * (limit + 64 * 1024 * 1024)
    del ballast
    assert (await parse_safely(TXT, b"hello", memory_bytes=limit)).blocks
