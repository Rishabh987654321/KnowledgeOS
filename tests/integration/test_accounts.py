"""Deleting an account: what goes, what stays, and that it can't come back by itself."""

import re
import time
from uuid import uuid4

import httpx
import pytest
from app.core.identity_provider import SupabaseIdentityProvider
from fastapi import FastAPI
from knowledgeos_common.scanner import NoScanner
from knowledgeos_common.storage import S3Storage
from knowledgeos_db import create_session_factory
from knowledgeos_rag.embeddings import FakeEmbeddings
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import FakeIdentityProvider, Org, Person, client_for, create_test_app, join, token
from worker.ingest import Tools
from worker.queue import claim
from worker.runner import run_job


async def everything(engine: AsyncEngine) -> str:
    """Every row of every table as text, read by the owner with RLS switched off for one look."""
    async with engine.connect() as connection:
        tables = list(
            await connection.scalars(
                text(
                    "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                    " AND relkind = 'r'"
                )
            )
        )
        rows = []
        for table in tables:
            await connection.execute(text(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY"))
            found = await connection.scalars(text(f"SELECT t::text FROM {table} t"))  # noqa: S608
            rows += [f"{table}: {row}" for row in found]
        await connection.rollback()  # which also switches RLS on again
    return "\n".join(rows)


async def chat(person: Person, path: str, question: str) -> None:
    created = await person.call("POST", f"{path}/conversations", expect=201)
    await person.call(
        "POST",
        f"{path}/conversations/{created.json()['id']}/messages/stream",
        json={"client_message_id": str(uuid4()), "message": question},
        expect=200,
    )


async def test_a_member_leaves_no_trace_of_who_they_were(
    acme: Org, globex: Org, handbook: str, owner_engine: AsyncEngine
) -> None:
    member = acme["member"]
    await chat(member, acme.path, "My unmistakable question about leave")
    # Also in an organization they have already been removed from, and one that only invited them.
    await join(globex.path, globex["owner"], member, "viewer")
    await chat(member, globex.path, "Another unmistakable question")
    await globex["owner"].call("DELETE", f"{globex.path}/members/{await member.id()}", expect=204)
    await globex["owner"].call(
        "POST", f"{globex.path}/invitations", json={"email": member.email, "role": "viewer"}
    )
    before = await everything(owner_engine)
    assert member.email in before
    assert before.count("unmistakable") >= 2

    plan = (await member.call("GET", "/auth/me/deletion", expect=200)).json()
    assert [org["slug"] for org in plan["left"]] == ["acme"]
    assert plan["deleted"] == plan["transfer_first"] == []
    done = await member.call("DELETE", "/auth/me", expect=200)
    assert done.json() == {"login_deleted": True}

    after = await everything(owner_engine)
    assert member.email not in after
    assert "unmistakable" not in after
    # Other people keep everything, and the documents stay with the organization.
    assert acme["viewer"].email in after
    assert "handbook.pdf" in after
    log = (await acme["owner"].call("GET", f"{acme.path}/audit-logs")).json()["items"]
    assert log[0]["action"] == "member.left"
    assert log[0]["actor_email"] == "Deleted account"
    people = (await acme["owner"].call("GET", f"{acme.path}/members")).json()["items"]
    assert len(people) == 3


async def test_an_old_login_does_not_bring_the_account_back(
    acme: Org, owner_engine: AsyncEngine
) -> None:
    viewer = acme["viewer"]
    await viewer.call("DELETE", "/auth/me", expect=200)
    for method, path in (("GET", "/auth/me"), ("GET", acme.path), ("DELETE", "/auth/me")):
        await viewer.call(method, path, expect=401)
    assert viewer.email not in await everything(owner_engine)


async def test_a_login_that_could_not_be_deleted_starts_empty(
    migrated: dict[str, str], clean_database: None
) -> None:
    app: FastAPI = create_test_app(migrated["DATABASE_URL"])
    provider: FakeIdentityProvider = app.state.identity_provider
    provider.can_delete = False
    async with client_for(app) as client:
        person = Person(client, "stays@test.test")
        await person.call("POST", "/orgs", json={"name": "Mine", "slug": "mine"}, expect=201)
        done = await person.call("DELETE", "/auth/me", expect=200)
        assert done.json() == {"login_deleted": False}
        await person.call("GET", "/auth/me", expect=401)
        # They log in again later, and find nothing. Then they can try once more.
        later = token(person.email, iat=int(time.time()) + 3)
        person.headers = {"Authorization": f"Bearer {later}"}
        assert (await person.call("GET", "/auth/me", expect=200)).json()["memberships"] == []


async def test_the_last_owner_must_hand_over_first(acme: Org, owner_engine: AsyncEngine) -> None:
    owner = acme["owner"]
    await owner.call("POST", "/orgs", json={"name": "Side", "slug": "side"}, expect=201)
    await chat(owner, acme.path, "Is this kept?")
    before = await everything(owner_engine)
    plan = (await owner.call("GET", "/auth/me/deletion", expect=200)).json()
    assert [org["slug"] for org in plan["transfer_first"]] == ["acme"]
    assert [org["slug"] for org in plan["deleted"]] == ["side"]
    refused = await owner.call("DELETE", "/auth/me", expect=409)
    assert refused.json()["error"]["code"] == "last_owner"
    assert "acme" in refused.json()["error"]["message"]
    assert await everything(owner_engine) == before  # all or nothing

    await owner.call(
        "POST",
        f"{acme.path}/ownership-transfer",
        json={"user_id": await acme["admin"].id()},
        expect=204,
    )
    await owner.call("DELETE", "/auth/me", expect=200)
    await acme["admin"].call("GET", acme.path, expect=200)


async def test_an_organization_without_anyone_else_goes_with_its_files(
    api: httpx.AsyncClient,
    acme: Org,
    handbook: str,
    owner_engine: AsyncEngine,
    worker_engine: AsyncEngine,
    storage: S3Storage,
) -> None:
    """Acme's member owns the private handbook, so its owner deletes a document they can't open."""
    owner = acme["owner"]
    pending = await owner.call(
        "POST", f"{acme.path}/invitations", json={"email": "late@test.test", "role": "viewer"}
    )
    for role in ("admin", "viewer", "member"):
        await owner.call("DELETE", f"{acme.path}/members/{await acme[role].id()}", expect=204)
    async with owner_engine.connect() as connection:
        await connection.execute(text("ALTER TABLE organizations DISABLE ROW LEVEL SECURITY"))
        tenant = await connection.scalar(text("SELECT id FROM organizations WHERE slug = 'acme'"))
        await connection.rollback()

    async def files() -> list[str]:
        return [
            file.key
            async for page in storage.list_files()
            for file in page
            if str(tenant) in file.key
        ]

    assert await files()
    await owner.call("DELETE", "/auth/me", expect=200)
    sessions = create_session_factory(worker_engine)
    while job := await claim(sessions):
        await run_job(Tools(sessions, storage, FakeEmbeddings(), NoScanner()), job)
    assert await files() == []
    # The people who were removed earlier still have accounts of their own.
    without_people = re.sub(r"\w+@acme\.test", "", await everything(owner_engine))
    for gone in ("handbook", "acme", "late@test.test", "twenty", "chunks:", "documents:"):
        assert gone not in without_people, gone

    late = Person(api, "late@test.test")
    await late.call(
        "POST", "/invitations/accept", json={"token": pending.json()["token"]}, expect=404
    )
    await late.call("POST", "/orgs", json={"name": "Acme", "slug": "acme"}, expect=201)


@pytest.mark.parametrize(("status", "deleted"), [(204, True), (404, False), (500, False)])
async def test_the_login_is_deleted_as_the_person_and_not_with_a_secret_key(
    status: int, deleted: bool
) -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        provider = SupabaseIdentityProvider(
            client, issuer="https://x.supabase.test/auth/v1", publishable_key="publishable"
        )
        assert await provider.delete_login("their-token") is deleted
    assert str(seen[0].url) == "https://x.supabase.test/rest/v1/rpc/delete_my_account"
    assert seen[0].headers["authorization"] == "Bearer their-token"
    assert seen[0].headers["apikey"] == "publishable"
