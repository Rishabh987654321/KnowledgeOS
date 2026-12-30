"""Replacing, switching, reindexing and deleting, through the API and the real worker code."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import worker.ingest
import worker.remove
from knowledgeos_common.scanner import NoScanner
from knowledgeos_common.storage import (
    ObjectMissingError,
    S3Storage,
    StorageError,
    StoredFile,
    normalized_key,
    original_key,
    upload_key,
)
from knowledgeos_db import create_session_factory, tenant_session
from knowledgeos_rag.embeddings import EmbeddingError, FakeEmbeddings
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine
from support import Org, Person, complete, create_collection, put_file, upload_document
from worker.ingest import Tools
from worker.queue import bury_lost_jobs, claim
from worker.reconcile import remove_orphaned_files, restart_deletes
from worker.runner import run_job

OLD = b"Staff receive twenty days of leave a year."
NEW = b"Staff receive thirty days of leave a year."
QUESTION = "How many days of leave do staff receive a year?"


@dataclass
class Doc:
    org: Org
    tools: Tools
    tenant: UUID
    collection: str
    id: str
    first: str

    @property
    def path(self) -> str:
        return f"{self.org.path}/documents/{self.id}"

    async def replace(
        self, content: bytes, *, role: str = "member", name: str = "leave 2027.txt"
    ) -> str:
        """Uploaded, but not processed yet. Returns the version's ID."""
        person = self.org[role]
        body = {"filename": name, "size_bytes": len(content)}
        started = (await person.call("POST", f"{self.path}/uploads", json=body, expect=201)).json()
        assert await put_file(started, content) == 200
        await complete(self.org, person, started)
        version: str = started["version_id"]
        return version

    async def work(self, tools: Tools | None = None) -> None:
        """Everything that is waiting, in order."""
        while job := await claim(self.tools.sessions):
            await run_job(tools or self.tools, job)

    async def show(self) -> dict[str, Any]:
        body: dict[str, Any] = (await self.org["member"].call("GET", self.path, expect=200)).json()
        return body

    async def versions(self) -> list[tuple[int, str, bool]]:
        rows = (await self.org["member"].call("GET", f"{self.path}/versions", expect=200)).json()
        return [(row["version_number"], row["status"], row["is_current"]) for row in rows]

    async def activate(self, version: str, *, role: str = "member", expect: int = 200) -> Any:
        body = {"version_id": version}
        return (
            await self.org[role].call(
                "PUT", f"{self.path}/active-version", json=body, expect=expect
            )
        ).json()

    async def ask(self) -> tuple[str, dict[str, Any]]:
        """A new chat. Returns its path and the saved answer."""
        member = self.org["member"]
        chat = (await member.call("POST", f"{self.org.path}/conversations", expect=201)).json()
        path = f"{self.org.path}/conversations/{chat['id']}/messages"
        body = {"client_message_id": str(uuid4()), "message": QUESTION}
        await member.call("POST", f"{path}/stream", json=body, expect=200)
        return path, (await member.call("GET", path, expect=200)).json()["items"][0]

    async def sql(self, statement: str, **values: Any) -> Any:
        """As the worker."""
        async with tenant_session(self.tools.sessions, tenant_id=self.tenant) as session:
            result: Any = await session.execute(text(statement), values)
            return [tuple(row) for row in result] if result.returns_rows else None

    def files(self, version: str) -> list[str]:
        key = original_key(self.tenant, UUID(self.id), UUID(version))
        return [
            key,
            normalized_key(self.tenant, UUID(self.id), UUID(version)),
            upload_key(key),
        ]


async def exists(storage: S3Storage, key: str) -> bool:
    try:
        await storage.head(key)
    except ObjectMissingError:
        return False
    return True


@pytest.fixture
def tools(worker_engine: AsyncEngine, storage: S3Storage) -> Tools:
    return Tools(create_session_factory(worker_engine), storage, FakeEmbeddings(), NoScanner())


@pytest.fixture
async def doc(acme: Org, tools: Tools) -> AsyncIterator[Doc]:
    collection = await create_collection(acme)
    upload = await upload_document(
        acme, acme["member"], collection, filename="leave 2026.txt", content=OLD
    )
    async with tools.sessions() as session:
        tenant = await session.scalar(text("SELECT tenant_id FROM ingestion_jobs LIMIT 1"))
    found = Doc(acme, tools, tenant, collection, upload["document_id"], upload["version_id"])
    await found.work()
    yield found


class Broken(FakeEmbeddings):
    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise EmbeddingError


async def test_a_replacement_takes_over_only_when_it_is_ready(doc: Doc) -> None:
    second = await doc.replace(NEW)
    waiting = await doc.show()
    assert (waiting["current_version_id"], waiting["title"]) == (doc.first, "leave 2026")
    assert waiting["latest_version"]["status"] == "queued"
    assert "twenty" in (await doc.ask())[1]["content"]
    await doc.work()
    ready = await doc.show()
    assert (ready["current_version_id"], ready["title"]) == (second, "leave 2027")
    assert await doc.versions() == [(2, "ready", True), (1, "ready", False)]
    answer = (await doc.ask())[1]
    assert "thirty" in answer["content"]
    assert "twenty" not in answer["content"]


async def test_a_broken_or_abandoned_replacement_changes_nothing(
    doc: Doc, owner_engine: AsyncEngine
) -> None:
    await doc.replace(b"   ")
    await doc.work()
    assert await doc.versions() == [(2, "failed", False), (1, "ready", True)]
    assert "twenty" in (await doc.ask())[1]["content"]

    # Refused on arrival: forgotten at once, but the document stays.
    member = doc.org["member"]
    body = {"filename": "x.pdf", "size_bytes": 5}
    started = (await member.call("POST", f"{doc.path}/uploads", json=body, expect=201)).json()
    await put_file(started, b"hello")
    await complete(doc.org, member, started, expect=415)
    assert len(await doc.versions()) == 2

    # Started and never sent: it stops showing after an hour, when it can't be finished any more.
    await member.call("POST", f"{doc.path}/uploads", json=body, expect=201)
    assert (await doc.show())["latest_version"]["status"] == "pending_upload"
    async with tenant_session(create_session_factory(owner_engine), tenant_id=doc.tenant) as s:
        await s.execute(
            text(
                "UPDATE document_versions SET created_at = now() - interval '61 minutes'"
                " WHERE status = 'pending_upload'"
            )
        )
    assert (await doc.show())["latest_version"]["status"] == "failed"
    assert len(await doc.versions()) == 2


async def test_replacements_at_the_same_moment_get_their_own_numbers(doc: Doc) -> None:
    await asyncio.gather(*(doc.replace(NEW) for _ in range(4)))
    assert [number for number, _, _ in await doc.versions()] == [5, 4, 3, 2, 1]
    await doc.work()
    assert [current for _, _, current in await doc.versions()] == [True, False, False, False, False]


async def test_going_back_to_an_older_version(doc: Doc) -> None:
    second = await doc.replace(NEW)
    await doc.work()
    shown = await doc.activate(doc.first)
    assert (shown["current_version_id"], shown["title"]) == (doc.first, "leave 2026")
    assert "twenty" in (await doc.ask())[1]["content"]

    # Reindexing either one doesn't undo the choice.
    await doc.org["member"].call("POST", f"{doc.path}/reindex", expect=202)
    await doc.sql(
        "UPDATE ingestion_jobs SET status = 'queued', kind = 'reindex' WHERE version_id = :v",
        v=UUID(second),
    )
    await doc.work()
    assert (await doc.show())["current_version_id"] == doc.first
    # A newer upload does.
    third = await doc.replace(NEW)
    await doc.work()
    assert (await doc.show())["current_version_id"] == third


async def test_only_a_ready_version_of_this_document_can_be_used(doc: Doc, globex: Org) -> None:
    broken = await doc.replace(b"   ")
    await doc.work()
    assert (await doc.activate(broken, expect=409))["error"]["code"] == "version_not_ready"
    other = await upload_document(doc.org, doc.org["member"], doc.collection)
    for wrong in (other["version_id"], str(uuid4())):
        assert (await doc.activate(wrong, expect=404))["error"]["code"] == "version_not_found"
    await doc.activate(doc.first, role="viewer", expect=403)
    assert (await doc.show())["current_version_id"] == doc.first


async def test_switching_at_the_same_moment_ends_with_one_active_version(doc: Doc) -> None:
    second = await doc.replace(NEW)
    await doc.work()
    await asyncio.gather(
        *(
            doc.activate(version, role=role)
            for version in (doc.first, second)
            for role in ("member", "admin", "owner")
        )
    )
    shown = await doc.show()
    expected = {doc.first: "leave 2026", second: "leave 2027"}
    assert shown["title"] == expected[shown["current_version_id"]]


async def test_reindexing_never_takes_the_document_offline(doc: Doc) -> None:
    member = doc.org["member"]
    results = await asyncio.gather(*(member.call("POST", f"{doc.path}/reindex") for _ in range(4)))
    assert sorted(r.status_code for r in results) == [202, 409, 409, 409]
    during = await doc.show()
    assert during["reindex"]["failed"] is False
    assert during["latest_version"]["status"] == "ready"
    assert "twenty" in (await doc.ask())[1]["content"]

    # It fails for good, and the document still works.
    await doc.sql("UPDATE ingestion_jobs SET attempt_count = 4 WHERE kind = 'reindex'")
    await doc.work(replace(doc.tools, embeddings=Broken()))
    failed = await doc.show()
    assert failed["reindex"]["failed"] is True
    assert failed["latest_version"]["status"] == "ready"
    assert "twenty" in (await doc.ask())[1]["content"]

    await member.call(
        "POST", f"{doc.org.path}/jobs/{failed['reindex']['job_id']}/retry", expect=202
    )
    await doc.work()
    assert (await doc.show())["reindex"] is None
    assert await doc.sql("SELECT count(*) FROM chunks") == [(1,)]


async def test_a_database_failure_at_the_last_step_undoes_all_of_it(
    doc: Doc, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = await doc.sql("SELECT id FROM chunks")
    second = await doc.replace(NEW)

    async def lost(*_: Any) -> None:
        raise OperationalError("COMMIT", None, Exception("connection lost"))

    with monkeypatch.context() as patch:
        patch.setattr(worker.ingest, "finish", lost)
        await doc.org["member"].call("POST", f"{doc.path}/reindex", expect=202)
        await doc.work()
    assert await doc.sql("SELECT id FROM chunks") == before
    assert await doc.versions() == [(2, "queued", False), (1, "ready", True)]
    assert "twenty" in (await doc.ask())[1]["content"]
    await doc.sql("UPDATE ingestion_jobs SET run_after = now()")
    await doc.work()
    assert (await doc.show())["current_version_id"] == second
    assert await doc.sql("SELECT count(*) FROM chunks") == [(2,)]


async def test_deleting_removes_every_trace(doc: Doc, storage: S3Storage) -> None:
    path, answer = await doc.ask()
    second = await doc.replace(NEW)
    await doc.work()
    member = doc.org["member"]
    keys = [*doc.files(doc.first), *doc.files(second)]
    assert [await exists(storage, key) for key in keys] == [True, True, False] * 2

    await member.call("DELETE", doc.path, expect=202)
    # Gone for people at once, before the worker did anything.
    await member.call("GET", doc.path, expect=404)
    await member.call("DELETE", doc.path, expect=404)
    for route in ("versions", "download-url"):
        await member.call("GET", f"{doc.path}/{route}", expect=404)
    listed = (await member.call("GET", f"{doc.org.path}/documents", expect=200)).json()
    assert listed["items"] == []
    assert (await doc.ask())[1]["citation_status"] == "insufficient_evidence"

    async def source() -> dict[str, Any]:
        items = (await member.call("GET", path, expect=200)).json()["items"]
        [saved] = [item for item in items if item["id"] == answer["id"]]
        assert saved["content"] == answer["content"]  # the answer itself is kept
        found: dict[str, Any] = saved["citations"][0]
        return found

    gone = {"available": False, "deleted": True, "document_title": None, "snippet": None}
    assert gone.items() <= (await source()).items()

    await doc.work()
    assert not any([await exists(storage, key) for key in keys])
    for table in ("documents", "document_versions", "parent_sections", "chunks", "ingestion_jobs"):
        left = await doc.sql(f"SELECT count(*) FROM {table}")  # noqa: S608
        assert left == [(0,)], table
    assert await doc.sql(
        "SELECT DISTINCT document_title, heading, snippet, page_start FROM message_citations"
    ) == [("", None, None, None)]
    assert gone.items() <= (await source()).items()
    # Now the collection is really empty.
    await member.call("DELETE", f"{doc.org.path}/collections/{doc.collection}", expect=204)


@pytest.mark.parametrize("step", ["citations", "files", "half the files", "rows"])
async def test_a_delete_that_is_interrupted_finishes_later(
    doc: Doc, storage: S3Storage, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    await doc.ask()
    await doc.org["member"].call("DELETE", doc.path, expect=202)

    class Died(BaseException):
        """Like kill -9: nothing gets to tidy up."""

    enter, delete = worker.remove.enter_stage, S3Storage.delete
    calls = 0

    async def dies(*args: Any) -> None:
        if args[2] == step:
            raise Died
        await enter(*args)

    async def dies_midway(self: S3Storage, key: str) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise Died
        await delete(self, key)

    with monkeypatch.context() as patch:
        patch.setattr(worker.remove, "enter_stage", dies)
        if step == "half the files":
            patch.setattr(S3Storage, "delete", dies_midway)
        job = await claim(doc.tools.sessions)
        assert job
        with pytest.raises(Died):
            await worker.remove.remove_document(doc.tools.sessions, storage, job)
    assert await doc.sql("SELECT status FROM ingestion_jobs WHERE kind = 'delete'") == [
        ("running",)
    ]
    assert await claim(doc.tools.sessions) is None  # still leased
    await doc.sql("UPDATE ingestion_jobs SET lease_expires_at = now() - interval '1 second'")
    await doc.work()
    assert await doc.sql("SELECT count(*) FROM documents") == [(0,)]
    assert not any([await exists(storage, key) for key in doc.files(doc.first)])


async def test_a_delete_never_gives_up_for_good(
    doc: Doc, storage: S3Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await doc.org["member"].call("DELETE", doc.path, expect=202)

    async def down(self: S3Storage, key: str) -> None:
        raise StorageError

    with monkeypatch.context() as patch:
        patch.setattr(S3Storage, "delete", down)
        await doc.sql("UPDATE ingestion_jobs SET attempt_count = 4 WHERE kind = 'delete'")
        await doc.work()
    status = "SELECT status, last_error_code FROM ingestion_jobs WHERE kind = 'delete'"
    assert await doc.sql(status) == [("dead", "storage_unavailable")]
    assert await exists(storage, doc.files(doc.first)[0])  # the rows still say where it is
    assert await restart_deletes(doc.tools.sessions) == 0  # not straight away
    await doc.sql("UPDATE ingestion_jobs SET finished_at = now() - interval '2 hours'")
    assert await restart_deletes(doc.tools.sessions) == 1
    await doc.work()
    assert await doc.sql("SELECT count(*) FROM documents") == [(0,)]

    assert await bury_lost_jobs(doc.tools.sessions) == 0


async def test_deleting_while_a_new_version_is_processed(doc: Doc, storage: S3Storage) -> None:
    second = await doc.replace(NEW)
    job = await claim(doc.tools.sessions)
    assert job

    class Slow(FakeEmbeddings):
        async def embed(self, texts: Sequence[str]) -> list[list[float]]:
            await doc.org["member"].call("DELETE", doc.path, expect=202)
            await doc.work()  # another worker deletes it completely meanwhile
            return await super().embed(texts)

    await run_job(replace(doc.tools, embeddings=Slow()), job)
    assert await doc.sql("SELECT count(*) FROM documents") == [(0,)]
    assert await doc.sql("SELECT count(*) FROM chunks") == [(0,)]
    assert not any([await exists(storage, key) for key in doc.files(second)])


async def test_a_source_deleted_while_the_answer_is_written_is_not_saved(
    doc: Doc, api: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from knowledgeos_rag.llm import FakeLLM

    write = FakeLLM.stream

    async def slow(self: FakeLLM, prompt: Any) -> Any:
        await doc.org["member"].call("DELETE", doc.path, expect=202)
        await doc.work()
        async for piece in write(self, prompt):
            yield piece

    monkeypatch.setattr(FakeLLM, "stream", slow)
    _, answer = await doc.ask()
    assert answer["citations"][0]["deleted"] is True
    assert await doc.sql("SELECT document_title, snippet FROM message_citations") == [("", None)]


async def test_who_may_delete(acme: Org, doc: Doc) -> None:
    async def allowed(person: Person) -> bool:
        body = (await person.call("GET", doc.path, expect=200)).json()
        assert body["can_delete"] is (body["access"] == "manage" or person is acme["member"])
        return bool(body["can_delete"])

    # The member uploaded it. Someone else with write access can replace it, but not delete it.
    writer = acme["viewer"]
    await acme["owner"].call(
        "PATCH", f"{acme.path}/members/{await writer.id()}", json={"role": "member"}, expect=204
    )
    assert not await allowed(writer)
    await writer.call("DELETE", doc.path, expect=403)
    await writer.call("POST", f"{doc.path}/reindex", expect=202)
    # The uploader can't once they may only read.
    await acme["owner"].call(
        "PATCH",
        f"{acme.path}/members/{await acme['member'].id()}",
        json={"role": "viewer"},
        expect=204,
    )
    for call in (("DELETE", doc.path), ("POST", f"{doc.path}/reindex")):
        await acme["member"].call(*call, expect=403)
    assert await allowed(acme["admin"])
    await acme["admin"].call("DELETE", doc.path, expect=202)


async def test_only_real_leftovers_are_removed(doc: Doc, storage: S3Storage) -> None:
    tenant, document = doc.tenant, UUID(doc.id)
    mine = doc.files(doc.first)
    gone = original_key(tenant, document, uuid4())
    stranger = original_key(uuid4(), uuid4(), uuid4())  # maybe another database's
    odd = f"{tenant}/notes.txt"
    leftovers = [gone, normalized_key(tenant, document, uuid4()), upload_key(gone), mine[2]]
    keep = [*mine[:2], stranger, odd]
    for key in (*leftovers, stranger, odd):
        await storage.write(key, b"x", content_type="text/plain")

    # Nothing is touched on its first day: it may still be on its way.
    await remove_orphaned_files(doc.tools.sessions, storage)
    assert all([await exists(storage, key) for key in (*leftovers, *keep)])

    later = datetime.now(UTC) + timedelta(hours=25)
    assert await remove_orphaned_files(doc.tools.sessions, storage, now=later) >= len(leftovers)
    assert not any([await exists(storage, key) for key in leftovers])
    assert all([await exists(storage, key) for key in keep])
    for key in (stranger, odd):
        await storage.delete(key)


async def test_every_page_of_files_is_read(storage: S3Storage) -> None:
    class Client:
        async def list_objects_v2(self, **options: Any) -> dict[str, Any]:
            number = int(options.get("ContinuationToken", 0))
            page = {"Contents": [{"Key": str(number), "LastModified": datetime.now(UTC)}]}
            more = {"IsTruncated": True, "NextContinuationToken": str(number + 1)}
            return page | (more if number < 2 else {})

    pages: list[list[StoredFile]] = [page async for page in S3Storage(Client(), "b").list_files()]
    assert [file.key for page in pages for file in page] == ["0", "1", "2"]
