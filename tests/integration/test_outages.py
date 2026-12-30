"""One service after another goes away while people work, and comes back. Nothing is restarted."""

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import pytest
from app.core.config import ApiSettings
from fastapi import FastAPI
from knowledgeos_common.scanner import NoScanner
from knowledgeos_common.storage import open_storage
from knowledgeos_db import create_engine, create_session_factory, engine
from knowledgeos_rag.embeddings import EmbeddingError, FakeEmbeddings
from knowledgeos_rag.llm import FakeLLM, LLMError
from knowledgeos_rag.rerank import FakeReranker, RerankError
from proxy import Proxy, proxy_to
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import (
    PDF,
    Org,
    Person,
    client_for,
    create_collection,
    create_test_app,
    put_file,
    start_upload,
    storage_settings,
    upload_document,
)
from worker import queue
from worker.ingest import Tools
from worker.queue import PostgresJobQueue
from worker.runner import run_job, take_jobs

DOCUMENT = b"# Leave\n\nEmployees receive twenty days of annual leave."
QUESTION = "How many days of annual leave do employees receive?"


@pytest.fixture
async def database(migrated: dict[str, str]) -> AsyncIterator[Proxy]:
    url = make_url(migrated["DATABASE_URL"])
    async with proxy_to(url.host or "", url.port or 5432) as proxy:
        yield proxy


@pytest.fixture
async def files() -> AsyncIterator[Proxy]:
    url = urlsplit(storage_settings().s3_endpoint_url)
    async with proxy_to(url.hostname or "", url.port or 8333) as proxy:
        yield proxy


def through(url: str, proxy: Proxy) -> str:
    return (
        make_url(url).set(host="127.0.0.1", port=proxy.port).render_as_string(hide_password=False)
    )


@pytest.fixture
async def app(migrated: dict[str, str], database: Proxy, files: Proxy) -> FastAPI:
    app = create_test_app(through(migrated["DATABASE_URL"], database))
    settings: ApiSettings = app.state.settings
    # Settings are read when the app starts, which is after this.
    object.__setattr__(settings, "s3_endpoint_url", f"http://127.0.0.1:{files.port}")
    return app


@pytest.fixture
async def broken(app: FastAPI, acme: Org) -> AsyncIterator[Org]:
    """The same organization, reached through the connections that can be broken."""
    async with client_for(app) as client:
        yield Org(acme.slug, {role: Person(client, acme[role].email) for role in ROLES})


ROLES = ("owner", "admin", "member", "viewer")


async def refused(person: Person, path: str, code: str, **request: Any) -> httpx.Response:
    response = await person.call(request.pop("method", "GET"), path, expect=503, **request)
    error = response.json()["error"]
    assert error["code"] == code
    assert error["request_id"]
    assert "127.0.0.1" not in response.text
    return response


async def test_the_database_goes_away_and_comes_back(broken: Org, database: Proxy) -> None:
    member = broken["member"]
    await member.call("GET", f"{broken.path}/documents", expect=200)
    await database.cut()
    down = await refused(member, f"{broken.path}/documents", "database_unavailable")
    assert down.headers["retry-after"] == "5"
    await refused(
        member,
        f"{broken.path}/collections",
        "database_unavailable",
        method="POST",
        json={"name": "Rules"},
    )
    await database.open()
    await member.call("GET", f"{broken.path}/documents", expect=200)
    listed = await member.call("GET", f"{broken.path}/collections", expect=200)
    assert listed.json()["items"] == []  # what was refused didn't happen


async def test_a_frozen_database_does_not_hold_people_forever(
    migrated: dict[str, str], database: Proxy, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert engine.STATEMENT_SECONDS <= 60
    monkeypatch.setattr(engine, "STATEMENT_SECONDS", 1)
    frozen = engine.create_engine(through(migrated["DATABASE_URL"], database))
    async with frozen.connect():
        pass  # back in the pool: the next one to need a connection gets this one
    database.freeze()
    try:
        async with asyncio.timeout(15):
            with pytest.raises((TimeoutError, OSError)):
                async with frozen.connect() as connection:
                    await connection.execute(text("SELECT 1"))
    finally:
        database.thaw()
    async with frozen.connect() as connection:
        assert await connection.scalar(text("SELECT 1")) == 1
    await frozen.dispose()


async def test_file_storage_goes_away_and_comes_back(broken: Org, acme: Org, files: Proxy) -> None:
    member = broken["member"]
    collection = await create_collection(broken)
    ready = await upload_document(acme, acme["member"], collection)
    waiting = await start_upload(acme, acme["member"], collection)
    assert await put_file(waiting, PDF) == 200
    complete = f"{broken.path}/documents/uploads/{waiting['version_id']}/complete"
    await files.cut()
    await refused(member, complete, "storage_unavailable", method="POST")
    # Everything that needs no file works on.
    await member.call("GET", f"{broken.path}/documents/{ready['document_id']}", expect=200)
    await files.open()
    await member.call("POST", complete, expect=200)


async def test_the_worker_outlives_the_database_and_storage(
    acme: Org,
    migrated: dict[str, str],
    database: Proxy,
    files: Proxy,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It neither stops nor loses the document. Waits between attempts are skipped here."""
    monkeypatch.setattr(queue, "FIRST_RETRY", timedelta(seconds=1))
    connections = create_engine(through(migrated["WORKER_DATABASE_URL"], database))
    settings = storage_settings().model_copy(
        update={"s3_endpoint_url": f"http://127.0.0.1:{files.port}"}
    )
    sessions = create_session_factory(connections)
    collection = await create_collection(acme)
    path = f"{acme.path}/documents"

    async def version() -> dict[str, Any]:
        listed = await acme["member"].call("GET", path, expect=200)
        found: dict[str, Any] = listed.json()["items"][0]["latest_version"]
        return found

    async def error() -> str | None:
        job = f"{acme.path}/jobs/{(await version())['job_id']}"
        found: str | None = (await acme["member"].call("GET", job, expect=200)).json()[
            "last_error_code"
        ]
        return found

    async with open_storage(settings) as storage:
        tools = Tools(sessions, storage, FakeEmbeddings(), NoScanner())
        await database.cut()
        await files.cut()
        working = asyncio.create_task(take_jobs(tools, PostgresJobQueue(sessions)))
        await upload_document(
            acme, acme["member"], collection, filename="leave.md", content=DOCUMENT
        )
        await asyncio.sleep(0.5)
        assert not working.done()
        assert (await version())["status"] == "queued"
        await database.open()  # now it takes the job, and can't read the file
        async with asyncio.timeout(30):
            while await error() != "storage_unavailable":  # noqa: ASYNC110
                await asyncio.sleep(0.1)
        await files.open()
        async with asyncio.timeout(30):
            while (await version())["status"] != "ready":  # noqa: ASYNC110
                await asyncio.sleep(0.1)
        assert not working.done()
        working.cancel()
        await asyncio.gather(working, return_exceptions=True)
    await connections.dispose()


async def test_each_ai_model_goes_away_and_comes_back(
    acme: Org, worker_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    await upload_document(
        acme,
        acme["member"],
        await create_collection(acme),
        filename="leave.md",
        content=DOCUMENT,
    )
    async with open_storage(storage_settings()) as storage:
        sessions = create_session_factory(worker_engine)
        tools = Tools(sessions, storage, FakeEmbeddings(), NoScanner())
        job = await PostgresJobQueue(sessions).claim()
        assert job
        await run_job(tools, job)
    created = await acme["member"].call("POST", f"{acme.path}/conversations", expect=201)
    chat = f"{acme.path}/conversations/{created.json()['id']}/messages/stream"

    async def ask() -> str:
        answer = await acme["member"].call(
            "POST",
            chat,
            json={"client_message_id": str(uuid4()), "message": QUESTION},
            expect=200,
        )
        return answer.text

    async def no_embedding(*_: object) -> None:
        raise EmbeddingError

    async def no_order(*_: object) -> None:
        raise RerankError

    async def no_answer(*_: object) -> AsyncIterator[str]:
        raise LLMError("down")
        yield ""

    for model, method, failure in (
        (FakeEmbeddings, "embed", no_embedding),
        (FakeReranker, "scores", no_order),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(model, method, failure)
            assert "twenty days" in await ask()  # not as well ordered, and still right
    with monkeypatch.context() as patch:
        patch.setattr(FakeLLM, "stream", no_answer)
        assert "provider_unavailable" in await ask()
    assert "twenty days" in await ask()
