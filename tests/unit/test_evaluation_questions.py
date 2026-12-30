"""The questions that measure quality have to be right themselves. No model is needed for this."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from app.core.filetypes import TYPES
from knowledgeos_rag.chunking import Section, chunk_document
from knowledgeos_rag.parsers import parse

HERE = Path(__file__).resolve().parents[1] / "evaluation"
sys.path.append(str(HERE))

from corpus import CORPUS, may_read  # noqa: E402

CASES = [
    json.loads(line)
    for path in sorted((HERE / "datasets").glob("*.jsonl"))
    for line in path.read_text().splitlines()
]


@pytest.fixture(scope="module")
def sections() -> dict[str, list[Section]]:
    return {
        file.name: chunk_document(parse(TYPES[Path(file.name).suffix], file.content()))
        for file in CORPUS
    }


def found(sections: list[Section], wanted: dict[str, Any]) -> str:
    """The text of the passages that count as the right source."""
    return "\n".join(
        section.content
        for section in sections
        for chunk in section.chunks
        if wanted.get("heading") in (None, chunk.heading)
        and wanted.get("contains", "") in chunk.content
        and (
            "page" not in wanted
            or (chunk.page_start or 0) <= wanted["page"] <= (chunk.page_end or 0)
        )
    )


def test_there_are_about_a_hundred_and_ids_are_unique() -> None:
    assert len(CASES) >= 100
    assert len({case["id"] for case in CASES}) == len(CASES)


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_the_expected_answer_is_in_its_source(
    case: dict[str, Any], sections: dict[str, list[Section]]
) -> None:
    assert (case["answerable"] is True) == bool(case["expected_sources"])
    readable = may_read(case["tenant"], case["user"])
    texts = []
    for wanted in case["expected_sources"]:
        assert wanted["document"] in readable
        text = found(sections[wanted["document"]], wanted)
        assert text, f"no such passage: {wanted}"
        texts.append(f"{wanted['document']} {text}".lower().replace("_", " "))
    for options in case["must_include"]:
        assert any(option.lower() in text for option in options for text in texts), options
    if case["kind"] == "unauthorized":  # the answer exists, but not for this person
        everything = " ".join(s.content for name in sections for s in sections[name]).lower()
        mine = " ".join(s.content for name in readable for s in sections[name]).lower()
        assert all(secret.lower() in everything for secret in case["must_not_include"])
        assert not all(secret.lower() in mine for secret in case["must_not_include"])
