"""The core promise: a search only ever finds what this person may read."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

import pytest
from app.repositories.retrieval import search
from knowledgeos_common.scanner import NoScanner
from knowledgeos_common.storage import S3Storage
from knowledgeos_db import create_session_factory, tenant_session
from knowledgeos_db.session import SessionFactory
from knowledgeos_rag.embeddings import FakeEmbeddings
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import Org, create_collection, upload_document
from worker.ingest import Tools
from worker.queue import claim
from worker.runner import run_job

EVERYONE = ("owner", "admin", "member", "viewer")


class Finder:
    def __init__(self, sessions: SessionFactory, tools: Tools) -> None:
        self.sessions = sessions
        self.tools = tools
        self.tenants: dict[str, UUID] = {}

    async def add(self, org: Org, collection_id: str, content: str) -> dict[str, Any]:
        document = await upload_document(
            org, org["member"], collection_id, filename="a.txt", content=content.encode()
        )
        job = await claim(self.tools.sessions)
        assert job
        self.tenants[org.slug] = job.tenant_id
        await run_job(self.tools, job)
        return document

    async def find(
        self, org: Org, role: str, *, only: Sequence[str] | None = None, tenant: Org | None = None
    ) -> set[str]:
        """What each way of searching finds, checked separately so neither can hide the other."""
        user_id = UUID(await org[role].id())
        tenant_id = self.tenants[(tenant or org).slug]
        [vector] = await FakeEmbeddings().embed(["secret salary plan"])
        results = []
        for embedding, keywords in ((vector, False), (None, True), (vector, True)):
            async with tenant_session(
                self.sessions, tenant_id=tenant_id, user_id=user_id
            ) as session:
                found = await search(
                    session,
                    tenant_id,
                    user_id,
                    queries=["secret salary plan"],
                    embeddings=None if embedding is None else [embedding],
                    embedding_model="fake",
                    collection_ids=None if only is None else [UUID(c) for c in only],
                    keywords=keywords,
                )
            results.append({c.content for c in found})
            assert {c.section_content for c in found} == results[-1]
        assert results[0] == results[1] == results[2]
        return results[0]


@pytest.fixture
def finder(app_engine: AsyncEngine, worker_engine: AsyncEngine, storage: S3Storage) -> Finder:
    tools = Tools(create_session_factory(worker_engine), storage, FakeEmbeddings(), NoScanner())
    return Finder(create_session_factory(app_engine), tools)


PUBLIC, PRIVATE, FOREIGN = "public salary plan", "secret salary plan", "foreign secret salary plan"


async def test_private_and_foreign_chunks_are_never_found(
    finder: Finder, acme: Org, globex: Org
) -> None:
    public = await create_collection(acme)
    private = await create_collection(acme, visibility="private")
    foreign = await create_collection(globex)
    await finder.add(acme, public, PUBLIC)
    await finder.add(acme, private, PRIVATE)
    await finder.add(globex, foreign, FOREIGN)

    assert await finder.find(acme, "member") == {PUBLIC, PRIVATE}  # made the private one
    for role in ("owner", "admin", "viewer"):
        assert await finder.find(acme, role) == {PUBLIC}, role
        assert await finder.find(acme, role, only=[private]) == set(), role
    for role in EVERYONE:
        assert await finder.find(globex, role) == {FOREIGN}, role
        # Asking for another organization's collections finds nothing, and widens nothing.
        assert await finder.find(globex, role, only=[public, private]) == set(), role
        assert await finder.find(acme, role, only=[foreign]) == set(), role
    assert await finder.find(acme, "member", only=[public]) == {PUBLIC}
    assert await finder.find(acme, "member", only=[]) == set()
    assert await finder.find(acme, "member", only=[str(uuid4())]) == set()


async def test_losing_access_takes_effect_on_the_next_search(finder: Finder, acme: Org) -> None:
    private = await create_collection(acme, visibility="private")
    await finder.add(acme, private, PRIVATE)
    grant = f"{acme.path}/collections/{private}/members/{await acme['viewer'].id()}"
    assert await finder.find(acme, "viewer") == set()
    await acme["member"].call("PUT", grant, json={"access_level": "read"})
    assert await finder.find(acme, "viewer") == {PRIVATE}
    await acme["member"].call("DELETE", grant)
    assert await finder.find(acme, "viewer") == set()


async def test_deleted_and_replaced_documents_are_not_found(finder: Finder, acme: Org) -> None:
    collection = await create_collection(acme)
    document = await finder.add(acme, collection, PUBLIC)
    assert await finder.find(acme, "viewer") == {PUBLIC}
    for change in ("current_version_id = NULL", "deleted_at = now()"):
        tenant_id = finder.tenants[acme.slug]
        where = f"UPDATE documents SET {change} WHERE id = :id"  # noqa: S608
        async with tenant_session(finder.sessions, tenant_id=tenant_id) as session:
            await session.execute(text(where), {"id": UUID(document["document_id"])})
        assert await finder.find(acme, "viewer") == set(), change
        async with tenant_session(finder.sessions, tenant_id=tenant_id) as session:
            await session.execute(
                text("UPDATE documents SET deleted_at = NULL, current_version_id = :v"),
                {"v": UUID(document["version_id"])},
            )
    assert await finder.find(acme, "viewer") == {PUBLIC}


async def test_vectors_of_another_model_are_never_compared(finder: Finder, acme: Org) -> None:
    await finder.add(acme, await create_collection(acme), PUBLIC)
    tenant_id, user_id = finder.tenants[acme.slug], UUID(await acme["member"].id())
    [vector] = await FakeEmbeddings().embed([PUBLIC])
    async with tenant_session(finder.sessions, tenant_id=tenant_id, user_id=user_id) as session:
        for model, count in (("fake", 1), ("another", 0)):
            found = await search(
                session,
                tenant_id,
                user_id,
                queries=[""],
                embeddings=[vector],
                embedding_model=model,
                keywords=False,
            )
            assert len(found) == count


@pytest.mark.parametrize(
    "query", ["", "the of and", "' | ! & <-> (", "AT&T a.test/x?b=1&c=2", "salary:* & !plan", "\\"]
)
async def test_any_text_is_a_safe_question(finder: Finder, acme: Org, query: str) -> None:
    await finder.add(acme, await create_collection(acme), PUBLIC)
    tenant_id, user_id = finder.tenants[acme.slug], UUID(await acme["member"].id())
    async with tenant_session(finder.sessions, tenant_id=tenant_id, user_id=user_id) as session:
        await search(
            session, tenant_id, user_id, queries=[query], embeddings=None, embedding_model="fake"
        )
