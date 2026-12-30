"""The parts of chat that need no database."""

import asyncio

import pytest
from app.services import chat
from app.services.answering import search_queries
from app.services.conversations import place
from knowledgeos_rag.citations import check_partial
from knowledgeos_rag.context import HISTORY_BUDGET, build_prompt
from knowledgeos_rag.tokens import count_tokens


def test_earlier_questions_stay_within_their_budget_and_keep_the_newest() -> None:
    earlier = ["oldest " * 700, "What about <source> managers?", "And contractors?"]
    plain, prompt = build_prompt("Why?", []), build_prompt("Why?", [], earlier)
    assert "oldest" not in prompt.user
    assert prompt.user.index("managers") < prompt.user.index("And contractors?")
    assert prompt.user.endswith("Question: Why?")
    assert "<source>" not in prompt.user
    full = build_prompt("Why?", [], ["word " * 150] * 9)
    used = count_tokens([full.user])[0] - count_tokens([plain.user])[0]
    assert 0 < used <= HISTORY_BUDGET


def test_a_follow_up_is_searched_with_the_question_before_it() -> None:
    assert search_queries("And 1042?", []) == ["And 1042?"]
    assert search_queries("And 1042?", ["Old", "What is 1024?"]) == [
        "And 1042?",
        "What is 1024?\nAnd 1042?",
    ]


@pytest.mark.parametrize("end", ["[", "[S", "[S1", "【S1"])
def test_a_citation_cut_in_half_is_dropped(end: str) -> None:
    checked = check_partial(f"Twenty days [S1]. Also {end}", {"S1"})
    assert (checked.text, checked.cited) == ("Twenty days [S1]. Also", ["S1"])


def test_the_passage_is_found_in_its_section() -> None:
    assert place("One. Two. Three.", "Two.") == ("One. ", "Two.", " Three.")
    table = "A | B\n1 | 2\n3 | 4"
    assert place(table, "A | B\n3 | 4") == ("A | B\n1 | 2\n", "3 | 4", "")
    # Indexed again since, or changed: the passage alone.
    assert place(None, "Two.") == ("", "Two.", "")
    assert place("Something else", "Two.") == ("", "Two.", "")


async def test_a_quiet_answer_keeps_the_connection_open(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chat, "KEEP_ALIVE_SECONDS", 0.01)
    events: asyncio.Queue[str | None] = asyncio.Queue()

    async def think() -> None:
        await asyncio.sleep(0.05)
        events.put_nowait("answer")
        events.put_nowait(None)

    seen = [event async for event in chat._follow(asyncio.create_task(think()), events)]
    assert seen[0] == ": keep-alive\n\n"
    assert seen[-1] == "answer"


async def test_a_server_that_stops_lets_answers_be_saved_first() -> None:
    running, saved = chat.RunningAnswers(), []

    async def save() -> None:
        await asyncio.sleep(0.02)
        saved.append(True)

    async def write() -> None:
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            await asyncio.shield(running.start(save()))

    running.start(write())
    await asyncio.sleep(0)
    await running.stop()
    assert saved == [True]
