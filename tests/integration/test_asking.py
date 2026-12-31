"""Ratings, questions left, suggested questions, search in chats and the first steps."""

from uuid import uuid4

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine
from support import Org, Person, create_collection

QUESTION = "How many working days of annual leave do employees receive?"


async def ask(org: Org, person: Person, question: str = QUESTION) -> tuple[str, str]:
    """The IDs of the new chat and of its answer."""
    chat = (await person.call("POST", f"{org.path}/conversations", expect=201)).json()["id"]
    await person.call(
        "POST",
        f"{org.path}/conversations/{chat}/messages/stream",
        json={"client_message_id": str(uuid4()), "message": question},
        expect=200,
    )
    messages = await person.call("GET", f"{org.path}/conversations/{chat}/messages", expect=200)
    return chat, messages.json()["items"][0]["id"]


async def test_rate_an_answer_change_it_and_take_it_back(acme: Org, handbook: str) -> None:
    member, owner = acme["member"], acme["owner"]
    chat, answer = await ask(acme, member)
    messages = f"{acme.path}/conversations/{chat}/messages"

    async def counts() -> dict[str, int]:
        usage = await owner.call("GET", f"{acme.path}/usage", expect=200)
        rated: dict[str, int] = usage.json()["answers_rated"]
        return rated

    for value, expected in (
        ("helpful", {"helpful": 1, "not_helpful": 0}),
        ("not_helpful", {"helpful": 0, "not_helpful": 1}),
        (None, {"helpful": 0, "not_helpful": 0}),
    ):
        path = f"{messages}/{answer}/feedback"
        await member.call("PUT", path, json={"value": value}, expect=204)
        saved = (await member.call("GET", messages)).json()["items"]
        assert saved[0]["feedback"] == value
        assert saved[1]["feedback"] is None
        assert await counts() == expected

    question = (await member.call("GET", messages)).json()["items"][1]["id"]
    refused = await member.call(
        "PUT", f"{messages}/{question}/feedback", json={"value": "helpful"}, expect=404
    )
    assert refused.json()["error"]["code"] == "answer_not_found"


async def test_a_rating_goes_with_its_chat(acme: Org, handbook: str) -> None:
    member = acme["member"]
    chat, answer = await ask(acme, member)
    path = f"{acme.path}/conversations/{chat}"
    await member.call(
        "PUT", f"{path}/messages/{answer}/feedback", json={"value": "helpful"}, expect=204
    )
    await member.call("DELETE", path, expect=204)
    usage = (await acme["owner"].call("GET", f"{acme.path}/usage")).json()
    assert usage["answers_rated"] == {"helpful": 0, "not_helpful": 0}


async def test_questions_left_counts_down_for_the_person_and_the_team(
    acme: Org, handbook: str
) -> None:
    async def left(role: str) -> int:
        body = (await acme[role].call("GET", f"{acme.path}/questions-left", expect=200)).json()
        assert body["limit"] == 10
        assert body["resets_at"].endswith("T00:00:00Z")
        found: int = body["left"]
        return found

    assert await left("member") == 10
    await ask(acme, acme["member"])
    assert await left("member") == 9
    assert await left("viewer") == 10
    for role in ("member", "owner"):
        for _ in range(9 if role == "member" else 5):
            await ask(acme, acme[role])
    assert await left("member") == 0
    # 15 of the team's 20 are used, so nobody has 10 left.
    assert await left("viewer") == 5


async def test_suggestions_come_only_from_documents_the_person_may_read(
    acme: Org, handbook: str
) -> None:
    path = f"{acme.path}/suggested-questions"
    found = (await acme["member"].call("GET", path, expect=200)).json()
    assert found
    assert all("handbook" in item["question"].lower() for item in found)
    for role in ("viewer", "admin", "owner"):
        assert (await acme[role].call("GET", path, expect=200)).json() == []

    inside = await acme["member"].call("GET", path, params={"collection_id": handbook})
    assert inside.json() == found
    empty = await create_collection(acme)
    other = await acme["member"].call("GET", path, params={"collection_id": empty})
    assert other.json() == []
    # Naming the collection doesn't open it.
    blocked = await acme["owner"].call("GET", path, params={"collection_id": handbook})
    assert blocked.json() == []


async def test_search_in_chats_looks_at_names_and_text_of_your_own(
    acme: Org, handbook: str
) -> None:
    member, path = acme["member"], f"{acme.path}/conversations"
    leave, _ = await ask(acme, member)
    other, _ = await ask(acme, member, "Is 100% of the travel paid?")
    await member.call("PATCH", f"{path}/{other}", json={"title": "Trips"}, expect=200)

    async def search(person: Person, words: str) -> list[str]:
        found = await person.call("GET", path, params={"q": words}, expect=200)
        return [item["id"] for item in found.json()["items"]]

    assert await search(member, "TRIPS") == [other]
    assert await search(member, "travel paid") == [other]
    assert await search(member, "annual leave") == [leave]
    assert await search(member, "0%") == [other]  # not a wildcard
    assert await search(member, "%") == [other]
    assert await search(member, "nothing like this") == []
    assert set(await search(member, "  ")) == {leave, other}
    assert await search(acme["owner"], "annual leave") == []


async def test_first_steps_follow_what_was_done(
    api: httpx.AsyncClient, acme: Org, worker_engine: AsyncEngine
) -> None:
    async def steps(person: Person, path: str) -> dict[str, bool]:
        found = await person.call("GET", f"{path}/dashboard", expect=200)
        body: dict[str, bool] = found.json()["first_steps"]
        return body

    alone = Person(api, "alone@new.test")
    await alone.call("POST", "/orgs", json={"name": "New", "slug": "new-org"}, expect=201)
    path = "/orgs/new-org"
    nothing = dict.fromkeys(("collection", "document", "question", "teammate"), False)
    assert await steps(alone, path) == nothing
    await alone.call("POST", f"{path}/collections", json={"name": "Rules"}, expect=201)
    await alone.call(
        "POST", f"{path}/invitations", json={"email": "b@new.test", "role": "viewer"}, expect=201
    )
    assert await steps(alone, path) == {**nothing, "collection": True, "teammate": True}
    await ask(Org("new-org", {}), alone)
    assert (await steps(alone, path))["question"] is True
    # A private collection isn't revealed.
    await create_collection(acme, visibility="private")
    assert (await steps(acme["viewer"], acme.path))["collection"] is False
