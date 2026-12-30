"""Conversations over HTTP. Streaming runs on a real server, because leaving early needs one."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import httpx
import pytest
import uvicorn
from app.services import answering
from knowledgeos_rag.context import Prompt, build_prompt
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import Org, Person, create_collection, create_test_app

QUESTION = "How many working days of annual leave do employees receive?"
Events = list[tuple[str, dict[str, Any]]]


def parse(body: str) -> Events:
    events = []
    for block in body.split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n") if line and line[0] != ":")
        if lines:
            events.append((lines["event"], json.loads(lines["data"])))
    return events


async def begin(org: Org, person: Person) -> str:
    created = await person.call("POST", f"{org.path}/conversations", expect=201)
    return f"{org.path}/conversations/{created.json()['id']}"


async def send(
    person: Person, chat: str, message: str = QUESTION, *, expect: int = 200, **body: Any
) -> httpx.Response:
    return await person.call(
        "POST",
        f"{chat}/messages/stream",
        json={"client_message_id": str(uuid4()), "message": message, **body},
        expect=expect,
    )


async def history(person: Person, chat: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = (
        await person.call("GET", f"{chat}/messages?limit=100", expect=200)
    ).json()["items"]
    return items[::-1]


async def used(owner_engine: AsyncEngine) -> int:
    async with owner_engine.connect() as connection:
        found = await connection.scalar(
            text("SELECT requests FROM provider_daily_usage WHERE provider = 'app'")
        )
    return found or 0


@pytest.fixture
async def server(migrated: dict[str, str], api: httpx.AsyncClient) -> AsyncIterator[str]:
    app = create_test_app(migrated["DATABASE_URL"])
    config = uvicorn.Config(app, port=0, log_config=None, ws="none")
    running = uvicorn.Server(config)
    task = asyncio.create_task(running.serve())
    while not running.started:  # noqa: ASYNC110
        await asyncio.sleep(0.01)
    port = running.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}/api/v1"
    running.should_exit = True
    await task


async def test_a_question_and_its_answer_are_saved(acme: Org, handbook: str) -> None:
    member = acme["member"]
    chat = await begin(acme, member)
    listed = await member.call("GET", f"{acme.path}/conversations", expect=200)
    assert listed.json()["items"] == []  # nothing was asked yet

    response = await send(member, chat)
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse(response.text)
    names = [name for name, _ in events]
    assert [data["stage"] for name, data in events if name == "status"] == [
        "retrieving",
        "reranking",
        "generating",
    ]
    assert names[-2:] == ["citations", "done"]
    done = events[-1][1]
    assert done["citation_status"] == "verified"
    assert "".join(data["text"] for name, data in events if name == "token") == done["text"]
    [source] = events[-2][1]["sources"]
    assert (source["document_title"], source["page_start"]) == ("handbook", 2)

    question, answer = await history(member, chat)
    assert (question["role"], question["content"]) == ("user", QUESTION)
    assert (answer["id"], answer["status"]) == (done["message_id"], "complete")
    assert (answer["content"], answer["citations"]) == (done["text"], [source])
    assert answer["reply_to"] == question["id"]
    [item] = (await member.call("GET", f"{acme.path}/conversations", expect=200)).json()["items"]
    assert item["title"] == QUESTION


async def test_sending_the_same_question_again_is_safe(
    acme: Org, handbook: str, owner_engine: AsyncEngine
) -> None:
    member, message_id = acme["member"], str(uuid4())
    chat = await begin(acme, member)
    first = parse((await send(member, chat, client_message_id=message_id)).text)
    again = parse((await send(member, chat, "changed", client_message_id=message_id)).text)
    assert again[-1] == first[-1]
    assert again[-2] == first[-2]
    assert len(await history(member, chat)) == 2
    assert await used(owner_engine) == 1


async def test_a_failed_answer_can_be_retried_without_repeating_the_question(
    acme: Org, handbook: str, owner_engine: AsyncEngine
) -> None:
    member, message_id = acme["member"], str(uuid4())
    chat = await begin(acme, member)
    broken = parse(
        (await send(member, chat, f"break midway: {QUESTION}", client_message_id=message_id)).text
    )
    name, data = broken[-1]
    assert (name, data["error"]["code"]) == ("error", "provider_unavailable")
    assert data["error"]["request_id"].startswith("req_")
    _, answer = await history(member, chat)
    assert (answer["status"], answer["error_code"]) == ("failed", "provider_unavailable")
    # What was shown is kept, with working citations.
    assert answer["content"] == "This is the first half [S1]."
    assert [c["source_id"] for c in answer["citations"]] == ["S1"]

    await send(member, chat, client_message_id=message_id)
    question, retried = await history(member, chat)
    assert retried["id"] == answer["id"]
    assert question["content"].startswith("break midway")
    assert await used(owner_engine) == 2  # part of each was shown


async def test_busy_models_say_when_to_come_back_and_cost_nothing(
    acme: Org, handbook: str, owner_engine: AsyncEngine
) -> None:
    member = acme["member"]
    chat = await begin(acme, member)
    name, data = parse((await send(member, chat, f"act busy: {QUESTION}")).text)[-1]
    assert (name, data["error"]["code"]) == ("error", "provider_quota_exceeded")
    assert data["error"]["details"] == {"retry_after": 90}
    assert await used(owner_engine) == 0


async def test_a_refused_question_is_not_saved(acme: Org, handbook: str) -> None:
    member = acme["member"]
    chat = await begin(acme, member)
    for _ in range(10):
        await send(member, chat)
    refused = await send(member, chat, "One more?", expect=429)
    assert refused.json()["error"]["code"] == "quota_exceeded"
    assert int(refused.headers["retry-after"]) > 0
    assert len(await history(member, chat)) == 20
    for bad in ("  ", "x" * 2001, "a\x00b"):
        await send(member, chat, bad, expect=422)


async def test_conversations_are_invisible_to_everyone_else(
    acme: Org, globex: Org, handbook: str
) -> None:
    member = acme["member"]
    chat = await begin(acme, member)
    done = parse((await send(member, chat)).text)[-1][1]
    source = f"{chat}/messages/{done['message_id']}/sources/S1"
    await member.call("GET", source, expect=200)
    others = [(acme[role], chat) for role in ("owner", "admin", "viewer")]
    others += [(globex["owner"], chat), (globex["owner"], chat.replace(acme.path, globex.path))]
    for person, path in others:
        await person.call("GET", path, expect=404)
        await person.call("PATCH", path, json={"title": "mine now"}, expect=404)
        await person.call("DELETE", path, expect=404)
        await person.call("GET", f"{path}/messages", expect=404)
        await person.call("GET", f"{path}/messages/{done['message_id']}/sources/S1", expect=404)
        await send(person, path, expect=404)
    for org, role in ((acme, "owner"), (acme, "viewer"), (globex, "owner")):
        listed = await org[role].call("GET", f"{org.path}/conversations", expect=200)
        assert listed.json()["items"] == []
    # A message of one conversation can't be reached through another.
    other = await begin(acme, member)
    await member.call("GET", source.replace(chat, other), expect=404)


async def test_rename_and_delete(acme: Org, handbook: str) -> None:
    member = acme["member"]
    chat = await begin(acme, member)
    await send(member, chat)
    renamed = await member.call("PATCH", chat, json={"title": "  Leave  "}, expect=200)
    assert renamed.json()["title"] == "Leave"
    for bad in ("", "   ", "x" * 121):
        await member.call("PATCH", chat, json={"title": bad}, expect=422)
    await send(member, chat)
    assert (await member.call("GET", chat, expect=200)).json()["title"] == "Leave"
    await member.call("DELETE", chat, expect=204)
    await member.call("GET", chat, expect=404)
    await member.call("GET", f"{chat}/messages", expect=404)


async def test_pages_of_messages_and_conversations(acme: Org) -> None:
    member = acme["member"]
    chats = [await begin(acme, member) for _ in range(3)]
    for number, chat in enumerate(chats):
        await send(member, chat, f"Question {number}")
    await send(member, chats[0], "Question 3")
    titles, cursor = [], ""
    for _ in range(3):
        page = (
            await member.call("GET", f"{acme.path}/conversations?limit=1{cursor}", expect=200)
        ).json()
        titles += [item["title"] for item in page["items"]]
        cursor = f"&cursor={page['next_cursor']}"
    assert titles == ["Question 0", "Question 2", "Question 1"]  # last used first
    assert page["next_cursor"] is None

    newest = (await member.call("GET", f"{chats[0]}/messages?limit=2", expect=200)).json()
    assert [m["role"] for m in newest["items"]] == ["assistant", "user"]
    older = (
        await member.call(
            "GET", f"{chats[0]}/messages?limit=2&cursor={newest['next_cursor']}", expect=200
        )
    ).json()
    assert older["items"][1]["content"] == "Question 0"


async def test_the_source_shows_the_passage_in_its_section(acme: Org, handbook: str) -> None:
    member = acme["member"]
    chat = await begin(acme, member)
    done = parse((await send(member, chat)).text)[-1][1]
    path = f"{chat}/messages/{done['message_id']}/sources"
    source = (await member.call("GET", f"{path}/S1", expect=200)).json()
    assert "twenty working days" in source["passage"]
    assert (source["heading"], source["page_start"], source["is_current"]) == (
        "Annual Leave",
        2,
        True,
    )
    await member.call("GET", f"{path}/S99", expect=404)
    await member.call("GET", f"{path}/x", expect=422)


async def test_losing_access_hides_old_sources_and_brings_no_old_evidence_back(
    acme: Org, handbook: str
) -> None:
    viewer, member = acme["viewer"], acme["member"]
    grant = f"{acme.path}/collections/{handbook}/members/{await viewer.id()}"
    await member.call("PUT", grant, json={"access_level": "read"})
    chat = await begin(acme, viewer)
    done = parse((await send(viewer, chat)).text)[-1][1]
    assert done["citation_status"] == "verified"
    source = f"{chat}/messages/{done['message_id']}/sources/S1"
    await viewer.call("GET", source, expect=200)

    await member.call("DELETE", grant)
    refused = await viewer.call("GET", source, expect=404)
    assert refused.json()["error"]["code"] == "source_not_available"
    _, answer = await history(viewer, chat)
    [citation] = answer["citations"]
    assert citation["available"] is False
    assert citation["deleted"] is False
    shown = {k for k, v in citation.items() if v is not None}
    assert shown == {"source_id", "available", "deleted"}
    again = parse((await send(viewer, chat, "And for how many working days again?")).text)[-1][1]
    assert again["citation_status"] == "insufficient_evidence"


async def test_the_model_sees_earlier_questions_but_never_earlier_answers(
    acme: Org, handbook: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    prompts: list[str] = []

    def build(*args: Any) -> Prompt:
        prompts.append((prompt := build_prompt(*args)).user)
        return prompt

    monkeypatch.setattr(answering, "build_prompt", build)
    member = acme["member"]
    other = await begin(acme, member)
    await send(member, other, "A question from another chat")
    chat = await begin(acme, member)
    await send(member, chat)
    answer = (await history(member, chat))[-1]["content"]
    await send(member, chat, "And in the first year?")
    assert f"- {QUESTION}" in prompts[-1]
    assert answer not in prompts[-1]
    assert "another chat" not in prompts[-1]


async def test_a_collection_filter_narrows_the_answer(acme: Org, handbook: str) -> None:
    member = acme["member"]
    other = await create_collection(acme)
    chat = await begin(acme, member)
    for collections, status in (([other], "insufficient_evidence"), ([handbook], "verified")):
        done = parse((await send(member, chat, collection_ids=collections)).text)[-1][1]
        assert done["citation_status"] == status


async def test_words_arrive_as_they_are_written_and_leaving_stops_the_model(
    acme: Org, handbook: str, server: str
) -> None:
    member = acme["member"]
    chat = await begin(acme, member)
    async with httpx.AsyncClient(base_url=server) as browser:
        body = {"client_message_id": str(uuid4()), "message": f"write slowly: {QUESTION}"}
        async with browser.stream(
            "POST", f"{chat}/messages/stream", json=body, headers=member.headers, timeout=10
        ) as response:
            seen, parts = "", response.aiter_text()
            while "Sentence number 3 " not in seen:
                seen += await anext(parts)
            # Only one answer at a time in a conversation, from any tab.
            busy = await send(member, chat, "Another?", expect=409)
            assert busy.json()["error"]["code"] == "message_in_progress"
            assert (await history(member, chat))[-1]["status"] == "streaming"

    async def ended() -> dict[str, Any]:
        while (answer := (await history(member, chat))[-1])["status"] == "streaming":  # noqa: ASYNC110
            await asyncio.sleep(0.05)
        return answer

    answer = await asyncio.wait_for(ended(), 5)
    assert answer["status"] == "cancelled"
    assert answer["content"].startswith("Sentence number 1 [S1]. Sentence number 2 [S1].")
    assert "Sentence number 100" not in answer["content"]
    assert [c["source_id"] for c in answer["citations"]] == ["S1"]
    await send(member, chat, "Another?")  # the conversation is free again


async def test_deleting_the_conversation_while_it_answers(
    acme: Org, handbook: str, server: str
) -> None:
    member = acme["member"]
    chat = await begin(acme, member)
    async with httpx.AsyncClient(base_url=server) as browser:
        body = {"client_message_id": str(uuid4()), "message": f"write slowly: {QUESTION}"}
        async with browser.stream(
            "POST", f"{chat}/messages/stream", json=body, headers=member.headers, timeout=10
        ) as response:
            async for part in response.aiter_text():
                if "Sentence" in part:
                    break
            await member.call("DELETE", chat, expect=204)
    await member.call("GET", chat, expect=404)


async def test_the_same_question_twice_at_the_same_moment(
    acme: Org, handbook: str, server: str, owner_engine: AsyncEngine
) -> None:
    member = acme["member"]
    chat = await begin(acme, member)
    body = {"client_message_id": str(uuid4()), "message": QUESTION}
    async with httpx.AsyncClient(base_url=server) as browser:
        answers = await asyncio.gather(
            *(
                browser.post(f"{chat}/messages/stream", json=body, headers=member.headers)
                for _ in range(4)
            )
        )
    assert {a.status_code for a in answers} <= {200, 409}
    assert len(await history(member, chat)) == 2
    assert await used(owner_engine) == 1


async def test_an_answer_left_behind_by_a_crash_can_be_retried(
    acme: Org, handbook: str, api: httpx.AsyncClient, app_engine: AsyncEngine
) -> None:
    member, message_id = acme["member"], str(uuid4())
    chat = await begin(acme, member)
    await send(member, chat, client_message_id=message_id)

    async def leave_behind(age: str) -> None:
        async with app_engine.begin() as connection:
            await connection.execute(
                text("SELECT set_config('app.user_id', :user, true)"), {"user": await member.id()}
            )
            await connection.execute(
                text(
                    "SELECT set_config('app.tenant_id', tenant_id::text, true)"
                    " FROM organization_members"
                )
            )
            await connection.execute(
                text(
                    "UPDATE messages SET status = 'streaming',"
                    " updated_at = now() - CAST(:age AS text)::interval WHERE role = 'assistant'"
                ),
                {"age": age},
            )

    await leave_behind("10 seconds")
    await send(member, chat, client_message_id=message_id, expect=409)
    await leave_behind("10 minutes")
    lost = (await history(member, chat))[-1]
    assert (lost["status"], lost["error_code"]) == ("failed", "interrupted")
    assert parse((await send(member, chat, client_message_id=message_id)).text)[-1][0] == "done"
    assert (await history(member, chat))[-1]["status"] == "complete"
