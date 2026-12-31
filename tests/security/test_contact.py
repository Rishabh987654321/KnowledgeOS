"""The contact form: the only thing somebody without an account can write."""

import asyncio
import logging
import os
import subprocess
import sys

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine
from support import ROOT, Org

MESSAGE = {
    "name": "Mira Holt",
    "email": "Mira@visitors.test",
    "topic": "privacy",
    "message": "Which of my details do you keep?",
}


async def saved(owner_engine: AsyncEngine) -> list[tuple[str, ...]]:
    async with owner_engine.connect() as connection:
        rows = await connection.execute(
            text("SELECT name, email, topic, message FROM contact_messages ORDER BY created_at")
        )
        return [tuple(row) for row in rows]


async def test_a_visitor_can_write_and_nothing_is_logged(
    api: httpx.AsyncClient, owner_engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        response = await api.post("/contact", json=MESSAGE)
    assert (response.status_code, response.content) == (204, b"")
    assert await saved(owner_engine) == [
        ("Mira Holt", "mira@visitors.test", "privacy", MESSAGE["message"])
    ]
    records = [f"{record.getMessage()} {vars(record)}" for record in caplog.records]
    assert not [line for line in records if "Holt" in line or "my details" in line]


@pytest.mark.parametrize(
    "change",
    [
        {"name": ""},
        {"name": "Two\nlines"},
        {"email": "nobody"},
        {"message": "short"},
        {"message": "x" * 4001},
        {"topic": "sales"},
    ],
)
async def test_unusable_messages_are_refused(
    api: httpx.AsyncClient, owner_engine: AsyncEngine, change: dict[str, str]
) -> None:
    assert (await api.post("/contact", json=MESSAGE | change)).status_code == 422
    assert await saved(owner_engine) == []


async def test_a_program_that_fills_in_the_hidden_field_is_ignored(
    api: httpx.AsyncClient, owner_engine: AsyncEngine
) -> None:
    response = await api.post("/contact", json=MESSAGE | {"website": "https://spam.test"})
    assert response.status_code == 204
    assert await saved(owner_engine) == []


async def test_limits_hold_even_when_messages_arrive_together(
    api: httpx.AsyncClient, owner_engine: AsyncEngine
) -> None:
    same = await asyncio.gather(*(api.post("/contact", json=MESSAGE) for _ in range(6)))
    assert sorted(r.status_code for r in same) == [204] * 3 + [429] * 3
    others = await asyncio.gather(
        *(api.post("/contact", json=MESSAGE | {"email": f"{n}@visitors.test"}) for n in range(20))
    )
    assert sorted(r.status_code for r in others) == [204] * 17 + [429] * 3
    assert len(await saved(owner_engine)) == 20
    # Both limits read the same, so the answer doesn't tell whether an address has written before.
    refused = [r for r in (*same, *others) if r.status_code == 429]
    assert {r.json()["error"]["message"] for r in refused} == {
        "We can't take more messages right now. Try again later, or write us an email"
    }
    assert refused[0].headers["retry-after"] == "3600"


@pytest.mark.parametrize("role_engine", ["app_engine", "worker_engine"], indirect=True)
async def test_the_app_and_worker_cannot_read_messages(
    api: httpx.AsyncClient, role_engine: AsyncEngine, acme: Org
) -> None:
    await api.post("/contact", json=MESSAGE)
    for statement in (
        "SELECT * FROM contact_messages",
        "DELETE FROM contact_messages",
        "INSERT INTO contact_messages (name, email, topic, message) VALUES ('a','b','other','c')",
    ):
        with pytest.raises(ProgrammingError, match="permission denied"):
            async with role_engine.begin() as connection:
                await connection.execute(text(statement))


async def test_whoever_runs_it_can_read_and_delete(
    api: httpx.AsyncClient, migrated: dict[str, str], owner_engine: AsyncEngine
) -> None:
    trick = MESSAGE | {"message": "Hello\x1b[2J there, this clears \u202escreens"}
    await api.post("/contact", json=trick)

    async def messages(*args: str) -> str:
        done = await asyncio.to_thread(
            subprocess.run,
            [sys.executable, "scripts/messages.py", *args],
            cwd=ROOT,
            env=os.environ | migrated,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout

    shown = await messages()
    assert "Mira Holt <mira@visitors.test>" in shown
    assert "Hello[2J there, this clears screens" in shown
    async with owner_engine.connect() as connection:
        message_id = await connection.scalar(text("SELECT id FROM contact_messages"))
    assert "Deleted" in await messages("--delete", str(message_id))
    assert await saved(owner_engine) == []
