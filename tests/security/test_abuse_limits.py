"""Doing something too often, or sending far too much."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from app.core.middleware import MAX_BODY_BYTES
from knowledgeos_db import create_session_factory, tenant_session
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import Org, create_collection, start_upload, unique_email


def limit(api: httpx.AsyncClient, **limits: int) -> None:
    for name, value in limits.items():
        settings = api._transport.app.state.settings  # type: ignore[attr-defined]
        assert hasattr(settings, name)
        setattr(settings, name, value)


async def invite(org: Org, role: str = "admin") -> httpx.Response:
    return await org[role].call(
        "POST", f"{org.path}/invitations", json={"email": unique_email(), "role": "viewer"}
    )


async def test_too_many_at_once_are_refused(api: httpx.AsyncClient, acme: Org) -> None:
    limit(api, max_invitations_per_user_hour=3)
    results = await asyncio.gather(*(invite(acme) for _ in range(8)))
    assert sorted(r.status_code for r in results) == [201] * 3 + [429] * 5
    refused = next(r for r in results if r.status_code == 429)
    assert refused.json()["error"]["code"] == "rate_limited"
    assert "Try again in" in refused.json()["error"]["message"]
    assert 3500 < int(refused.headers["retry-after"]) <= 3600


async def test_the_limit_follows_the_person_and_ends(
    api: httpx.AsyncClient, acme: Org, app_engine: AsyncEngine
) -> None:
    limit(api, max_conversations_per_user_hour=1)
    member = acme["member"]
    path = f"{acme.path}/conversations"
    await member.call("POST", path, expect=201)
    await member.call("POST", path, expect=429)
    await acme["viewer"].call("POST", path, expect=201)  # someone else isn't affected
    # Starting another organization doesn't help.
    await member.call("POST", "/orgs", json={"name": "Side", "slug": "side-door"}, expect=201)
    await member.call("POST", "/orgs/side-door/conversations", expect=429)
    me = UUID(await member.id())
    async with tenant_session(create_session_factory(app_engine), user_id=me) as session:
        await session.execute(
            text("UPDATE rate_limits SET window_start = window_start - interval '1 hour'")
        )
    await member.call("POST", path, expect=201)
    await member.call("POST", path, expect=429)


async def test_every_other_action_has_a_limit(api: httpx.AsyncClient, acme: Org) -> None:
    collection = await create_collection(acme)
    limit(
        api,
        max_organizations_per_user_day=0,
        max_collections_per_user_hour=0,
        max_uploads_per_user_hour=0,
    )
    member = acme["member"]
    await member.call("POST", "/orgs", json={"name": "x", "slug": "one-more"}, expect=429)
    await member.call("POST", f"{acme.path}/collections", json={"name": "x"}, expect=429)
    refused = await start_upload(acme, member, collection, expect=429)
    assert refused["error"]["code"] == "rate_limited"


async def test_what_fails_is_not_counted(api: httpx.AsyncClient, acme: Org) -> None:
    limit(api, max_collections_per_user_hour=1)
    await create_collection(acme, "admin", name="Taken")
    path, member = f"{acme.path}/collections", acme["member"]
    for _ in range(3):
        await member.call("POST", path, json={"name": "Taken"}, expect=409)
    await member.call("POST", path, json={"name": "Free"}, expect=201)


async def test_a_huge_request_is_refused_before_login(api: httpx.AsyncClient) -> None:
    sent = 0

    async def endless() -> AsyncIterator[bytes]:
        nonlocal sent
        while True:
            sent += 1
            yield b"x" * 16_384

    # No length is announced, so it has to be noticed while it arrives.
    response = await api.post("/orgs", content=endless())
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"
    assert sent <= MAX_BODY_BYTES // 16_384 + 2


async def test_the_longest_question_still_fits(acme: Org) -> None:
    chat: dict[str, Any] = (
        await acme["member"].call("POST", f"{acme.path}/conversations", expect=201)
    ).json()
    response = await acme["member"].call(
        "POST",
        f"{acme.path}/conversations/{chat['id']}/messages/stream",
        json={"client_message_id": chat["id"], "message": "\U0001f600" * 2000},
    )
    assert response.status_code == 200


@pytest.mark.parametrize("path", ["/health/live", "/auth/me"])
async def test_answers_are_never_cached_or_guessed_at(api: httpx.AsyncClient, path: str) -> None:
    response = await api.get(path)
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
