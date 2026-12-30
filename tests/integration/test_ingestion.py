"""The worker against the real database and storage, with fake vectors."""

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

import pytest
import worker.ingest
import worker.runner
from documents import budget_xlsx, handbook_pdf, policy_docx
from knowledgeos_common.scanner import NoScanner
from knowledgeos_common.storage import S3Storage, StorageError, normalized_key, original_key
from knowledgeos_db import create_session_factory, tenant_session
from knowledgeos_db.session import SessionFactory
from knowledgeos_rag.embeddings import (
    EmbeddingError,
    EmbeddingQuotaError,
    EmbeddingRefusedError,
    FakeEmbeddings,
)
from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import Org, create_collection, upload_document
from worker.ingest import Tools, ingest
from worker.queue import Job, LeaseLostError, bury_lost_jobs, claim, renew
from worker.runner import run_job


@pytest.fixture
def tools(worker_engine: AsyncEngine, storage: S3Storage) -> Tools:
    return Tools(create_session_factory(worker_engine), storage, FakeEmbeddings(), NoScanner())


class Uploaded:
    """A document waiting to be indexed, and ways to look at what happened to it."""

    def __init__(self, tools: Tools, tenant_id: UUID, document_id: UUID, version_id: UUID) -> None:
        self.tools = tools
        self.tenant_id = tenant_id
        self.document_id = document_id
        self.version_id = version_id

    async def sql(
        self, statement: str, *, sessions: SessionFactory | None = None, **values: Any
    ) -> Sequence[Row[Any]]:
        """As the worker, unless other sessions are given."""
        async with tenant_session(
            sessions or self.tools.sessions, tenant_id=self.tenant_id
        ) as session:
            result: Any = await session.execute(
                text(statement),
                {"v": self.version_id, **values} if ":v" in statement else values,
            )
            return result.all() if result.returns_rows else []

    async def state(self) -> tuple[Any, ...]:
        """Version status, its error, job status, and whether it is the active version."""
        [row] = await self.sql(
            "SELECT v.status, v.error_code, j.status, d.current_version_id = v.id"
            " FROM document_versions v JOIN ingestion_jobs j ON j.version_id = v.id"
            " JOIN documents d ON d.id = v.document_id WHERE v.id = :v"
        )
        return tuple(row)

    async def chunks(self) -> int:
        [[count]] = await self.sql("SELECT count(*) FROM chunks WHERE version_id = :v")
        return int(count)

    async def due(self) -> None:
        await self.sql("UPDATE ingestion_jobs SET run_after = now() WHERE version_id = :v")

    async def expire_lease(self) -> None:
        await self.sql(
            "UPDATE ingestion_jobs SET lease_expires_at = now() - interval '1 second'"
            " WHERE version_id = :v"
        )


Uploader = Callable[..., Any]


@pytest.fixture
async def upload(acme: Org, tools: Tools) -> AsyncIterator[Uploader]:
    collection = await create_collection(acme)

    async def start(filename: str = "handbook.pdf", content: bytes | None = None) -> Uploaded:
        upload = await upload_document(
            acme, acme["member"], collection, filename=filename, content=content or handbook_pdf()
        )
        async with tools.sessions() as session:
            tenant = await session.scalar(
                text("SELECT tenant_id FROM ingestion_jobs WHERE version_id = :v"),
                {"v": UUID(upload["version_id"])},
            )
        return Uploaded(tools, tenant, UUID(upload["document_id"]), UUID(upload["version_id"]))

    yield start


async def next_job(tools: Tools) -> Job:
    job = await claim(tools.sessions)
    assert job
    return job


READY = ("ready", None, "succeeded", True)


async def test_a_pdf_becomes_searchable_chunks_with_pages(
    upload: Uploader, tools: Tools, storage: S3Storage, acme: Org
) -> None:
    document = await upload()
    await run_job(tools, await next_job(tools))
    assert await document.state() == READY
    rows = await document.sql(
        "SELECT s.section_path, c.heading, c.page_start, c.page_end, c.embedding_model,"
        " vector_dims(c.embedding) FROM chunks c"
        " JOIN parent_sections s ON s.id = c.parent_section_id"
        " WHERE c.search_vector @@ websearch_to_tsquery('english', 'twenty days annual leave')"
    )
    assert [tuple(row) for row in rows] == [
        (["Leave Policy", "Annual Leave"], "Annual Leave", 2, 2, "fake", 1024)
    ]
    key = normalized_key(document.tenant_id, document.document_id, document.version_id)
    assert (await storage.head(key)).size > 100
    shown = await acme["viewer"].call(
        "GET", f"{acme.path}/documents/{document.document_id}", expect=200
    )
    assert shown.json()["latest_version"]["status"] == "ready"
    assert shown.json()["latest_version"]["page_count"] == 3
    assert shown.json()["current_version_id"] == str(document.version_id)
    assert await claim(tools.sessions) is None


@pytest.mark.parametrize(
    ("filename", "content", "query", "heading"),
    [
        ("travel.docx", policy_docx(), "London", "Expenses"),
        ("budget.xlsx", budget_xlsx(), "campaign", "Marketing (rows 1-6)"),
        ("notes.md", b"# Door codes\n\nThe side door uses KX-4471.", "KX-4471", "Door codes"),
        ("notes.txt", b"The side door uses KX-4471.", "KX-4471", None),
    ],
)
async def test_every_other_format(
    upload: Uploader, tools: Tools, filename: str, content: bytes, query: str, heading: str
) -> None:
    document = await upload(filename, content)
    await run_job(tools, await next_job(tools))
    assert await document.state() == READY
    rows = await document.sql(
        "SELECT heading FROM chunks WHERE search_vector @@ websearch_to_tsquery('english', :q)",
        q=query,
    )
    assert [row.heading for row in rows] == [heading]


async def test_a_bad_file_fails_at_once_with_a_reason(upload: Uploader, tools: Tools) -> None:
    document = await upload(content=b"%PDF-1.7\nhello")
    await run_job(tools, await next_job(tools))
    assert await document.state() == ("failed", "damaged_file", "dead", None)
    assert await claim(tools.sessions) is None


async def test_two_workers_never_take_the_same_job(
    upload: Uploader, migrated: dict[str, str]
) -> None:
    from knowledgeos_db import create_engine

    for number in range(4):
        await upload(f"{number}.txt", b"hello")
    engine = create_engine(migrated["WORKER_DATABASE_URL"], pool_size=8)
    try:
        jobs = await asyncio.gather(*(claim(create_session_factory(engine)) for _ in range(8)))
    finally:
        await engine.dispose()
    taken = [job.id for job in jobs if job]
    assert len(taken) == len(set(taken)) == 4


class Crash(BaseException):
    """Like the process being killed: nothing gets to clean up."""


STAGES = ("validate", "scan", "parse", "chunk", "embed", "index")


@pytest.mark.parametrize("stage", [*STAGES, "before commit"])
async def test_a_crash_at_any_stage_leaves_nothing_half_done(
    upload: Uploader, tools: Tools, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    document = await upload()
    reached = []

    async def crash_on_stage(sessions: Any, job: Job, name: str) -> None:
        reached.append(name)
        if name == stage:
            raise Crash
        await worker.queue.enter_stage(sessions, job, name)

    async def crash_before_commit(session: Any, job: Job) -> None:
        # Everything has been written, and is still invisible to everyone else.
        [count] = (await session.execute(text("SELECT count(*) FROM chunks"))).one()
        assert count > 0
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(worker.ingest, "enter_stage", crash_on_stage)
        if stage == "before commit":
            patch.setattr(worker.ingest, "finish", crash_before_commit)
        with pytest.raises(Crash):
            await ingest(tools, await next_job(tools))
    assert reached[-1] == (stage if stage in STAGES else "index")
    assert await document.state() == ("processing", None, "running", None)
    assert await document.chunks() == 0

    assert await claim(tools.sessions) is None  # the lease still protects it
    await document.expire_lease()
    job = await next_job(tools)
    assert job.attempt == 2
    await run_job(tools, job)
    assert await document.state() == READY
    [[count, unique]] = await document.sql(
        "SELECT count(*), count(DISTINCT chunk_index) FROM chunks WHERE version_id = :v"
    )
    assert count == unique > 0


async def test_running_a_finished_job_again_makes_no_duplicates(
    upload: Uploader, tools: Tools
) -> None:
    document = await upload()
    await run_job(tools, await next_job(tools))
    before = await document.chunks()
    await document.sql(
        "UPDATE ingestion_jobs SET status = 'queued', kind = 'reindex' WHERE version_id = :v"
    )
    await run_job(tools, await next_job(tools))
    assert await document.state() == READY
    assert await document.chunks() == before


async def test_a_worker_that_lost_its_lease_writes_nothing(upload: Uploader, tools: Tools) -> None:
    document = await upload()
    slow = await next_job(tools)
    await document.expire_lease()
    await run_job(tools, await next_job(tools))
    assert await document.state() == READY
    before = await document.sql("SELECT id FROM chunks WHERE version_id = :v ORDER BY id")
    with pytest.raises(LeaseLostError):
        await ingest(tools, slow)
    with pytest.raises(LeaseLostError):
        await renew(tools.sessions, slow)
    await run_job(tools, slow)  # gives up quietly
    after = await document.sql("SELECT id FROM chunks WHERE version_id = :v ORDER BY id")
    assert await document.state() == READY
    assert after == before


async def test_work_stops_when_the_lease_is_lost(
    upload: Uploader, tools: Tools, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = await upload()
    stopped = asyncio.Event()

    class Slow(FakeEmbeddings):
        async def embed(self, texts: Sequence[str]) -> list[list[float]]:
            await document.sql("UPDATE ingestion_jobs SET attempt_count = 9 WHERE version_id = :v")
            try:
                await asyncio.sleep(30)
            finally:
                stopped.set()
            return []

    monkeypatch.setattr(worker.runner, "RENEW_EVERY_SECONDS", 0.05)
    async with asyncio.timeout(10):
        await run_job(replace(tools, embeddings=Slow()), await next_job(tools))
    assert stopped.is_set()


class Failing(FakeEmbeddings):
    def __init__(self, error: Exception) -> None:
        self.error = error

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise self.error


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (EmbeddingError(), "embedding_unavailable"),
        (EmbeddingRefusedError(), "embedding_refused"),
        (StorageError("down"), "storage_unavailable"),
        (RuntimeError("a bug"), "internal_error"),
    ],
)
async def test_temporary_trouble_is_retried_with_growing_waits_then_given_up(
    upload: Uploader, tools: Tools, error: Exception, code: str
) -> None:
    document = await upload("a.txt", b"hello")
    broken = replace(tools, embeddings=Failing(error))
    waits = []
    for _ in range(4):
        await run_job(broken, await next_job(tools))
        assert await document.state() == ("queued", None, "queued", None)
        assert await claim(tools.sessions) is None  # not before its time
        [[wait, last]] = await document.sql(
            "SELECT extract(epoch FROM run_after - now())::int, last_error_code FROM ingestion_jobs"
            " WHERE version_id = :v"
        )
        assert last == code
        waits.append(wait)
        await document.due()
    assert waits == pytest.approx([30, 120, 480, 1920], abs=5)
    await run_job(broken, await next_job(tools))
    assert await document.state() == ("failed", code, "dead", None)


async def test_a_used_up_quota_waits_for_tomorrow_without_losing_an_attempt(
    upload: Uploader, tools: Tools
) -> None:
    document = await upload("a.txt", b"hello")
    await run_job(replace(tools, embeddings=Failing(EmbeddingQuotaError())), await next_job(tools))
    assert await document.state() == ("queued", None, "queued", None)
    [[attempts, on_time]] = await document.sql(
        "SELECT attempt_count, run_after = date_trunc('day', now(), 'UTC') + interval '1 day 5 min'"
        " FROM ingestion_jobs WHERE version_id = :v"
    )
    assert (attempts, on_time) == (0, True)


async def test_shutting_down_hands_the_job_back(upload: Uploader, tools: Tools) -> None:
    document = await upload("a.txt", b"hello")
    started = asyncio.Event()

    class Endless(FakeEmbeddings):
        async def embed(self, texts: Sequence[str]) -> list[list[float]]:
            started.set()
            await asyncio.sleep(60)
            return []

    task = asyncio.create_task(run_job(replace(tools, embeddings=Endless()), await next_job(tools)))
    async with asyncio.timeout(10):
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert await document.state() == ("queued", None, "queued", None)
    job = await next_job(tools)  # straight away, and the attempt didn't count
    assert job.attempt == 1
    await run_job(tools, job)
    assert await document.state() == READY


async def test_a_job_lost_on_its_last_attempt_is_ended(upload: Uploader, tools: Tools) -> None:
    document = await upload("a.txt", b"hello")
    await document.sql("UPDATE ingestion_jobs SET attempt_count = 4 WHERE version_id = :v")
    await next_job(tools)
    assert await bury_lost_jobs(tools.sessions) == 0  # still being worked on
    await document.expire_lease()
    assert await claim(tools.sessions) is None
    assert await bury_lost_jobs(tools.sessions) == 1
    assert await document.state() == ("failed", "worker_lost", "dead", None)


async def new_version(
    document: Uploaded, tools: Tools, app_engine: AsyncEngine, number: int, content: bytes
) -> Uploaded:
    """What uploading a replacement will do in phase 8. The app does it: the worker may not."""
    import hashlib

    version, sessions = uuid4(), create_session_factory(app_engine)
    key = original_key(document.tenant_id, document.document_id, version)
    await tools.storage.write(key, content, content_type="text/plain")
    await document.sql(
        "INSERT INTO document_versions (id, tenant_id, document_id, version_number,"
        " original_filename, mime_type, size_bytes, storage_key, content_hash, status, uploaded_by)"
        " SELECT :id, tenant_id, document_id, :n, 'a.txt', 'text/plain', 1, :key, :hash, 'queued',"
        " uploaded_by FROM document_versions WHERE id = :v",
        sessions=sessions,
        id=version,
        n=number,
        key=key,
        hash=hashlib.sha256(content).hexdigest(),
    )
    await document.sql(
        "INSERT INTO ingestion_jobs (tenant_id, document_id, version_id, kind)"
        " VALUES (:t, :d, :id, 'ingest')",
        sessions=sessions,
        t=document.tenant_id,
        d=document.document_id,
        id=version,
    )
    return Uploaded(tools, document.tenant_id, document.document_id, version)


async def test_a_failed_new_version_leaves_the_old_one_active(
    upload: Uploader, tools: Tools, app_engine: AsyncEngine
) -> None:
    first = await upload("a.txt", b"hello")
    await run_job(tools, await next_job(tools))
    second = await new_version(first, tools, app_engine, 2, b"  ")
    await run_job(tools, await next_job(tools))
    assert await second.state() == ("failed", "empty_document", "dead", False)
    assert await first.state() == READY
    assert await first.chunks() == 1


async def test_a_slow_old_version_does_not_replace_a_newer_one(
    upload: Uploader, tools: Tools, app_engine: AsyncEngine
) -> None:
    first = await upload("a.txt", b"hello")
    slow = await next_job(tools)
    second = await new_version(first, tools, app_engine, 2, b"newer")
    await run_job(tools, await next_job(tools))
    assert await second.state() == READY
    await run_job(tools, slow)
    assert await first.state() == ("ready", None, "succeeded", False)
    assert await second.state() == READY


async def test_a_file_changed_in_storage_is_refused(upload: Uploader, tools: Tools) -> None:
    document = await upload("a.txt", b"hello")
    key = original_key(document.tenant_id, document.document_id, document.version_id)
    await tools.storage.write(key, b"other", content_type="text/plain")
    await run_job(tools, await next_job(tools))
    assert (await document.state())[1] == "file_changed"
    await tools.storage.delete(key)
    await document.sql("UPDATE ingestion_jobs SET status = 'queued' WHERE version_id = :v")
    await run_job(tools, await next_job(tools))
    assert (await document.state())[1] == "file_missing"


async def test_no_transaction_is_open_during_slow_calls(
    upload: Uploader, tools: Tools, owner_engine: AsyncEngine
) -> None:
    await upload("a.txt", b"hello")
    open_transactions = []

    class Watching(FakeEmbeddings):
        async def embed(self, texts: Sequence[str]) -> list[list[float]]:
            async with tools.sessions() as session:
                open_transactions.extend(
                    await session.scalars(
                        text(
                            "SELECT state FROM pg_stat_activity WHERE usename = current_user"
                            " AND pid <> pg_backend_pid() AND state LIKE 'idle in transaction%'"
                        )
                    )
                )
            return await super().embed(texts)

    await run_job(replace(tools, embeddings=Watching()), await next_job(tools))
    assert open_transactions == []


async def test_document_text_stays_out_of_the_logs(
    upload: Uploader, tools: Tools, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    await upload("a.txt", b"the hunter2 secret")
    broken = replace(tools, embeddings=Failing(RuntimeError("a bug near hunter2")))
    await run_job(broken, await next_job(tools))
    from knowledgeos_common.logging import JsonFormatter

    lines = [JsonFormatter().format(r) for r in caplog.records if r.name.startswith("worker")]
    assert lines
    assert not any("hunter2" in line for line in lines)


async def test_malware_is_never_parsed(
    upload: Uploader, tools: Tools, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Alarm:
        async def is_clean(self, content: bytes) -> bool:
            return content != b"virus"

    async def never(*_: object) -> None:
        raise AssertionError("parsed an infected file")

    monkeypatch.setattr(worker.ingest, "parse_safely", never)
    document = await upload("a.txt", b"virus")
    await run_job(replace(tools, scanner=Alarm()), await next_job(tools))
    assert await document.state() == ("failed", "malware_found", "dead", None)


async def test_job_shows_its_stage_and_a_failed_one_can_be_retried(
    upload: Uploader, tools: Tools, acme: Org, globex: Org
) -> None:
    document = await upload("a.txt", b"hello")
    page = f"{acme.path}/documents/{document.document_id}"
    viewer, member = acme["viewer"], acme["member"]
    seen = []

    class Looking(FakeEmbeddings):
        async def embed(self, texts: Sequence[str]) -> list[list[float]]:
            seen.append((await viewer.call("GET", page, expect=200)).json()["latest_version"])
            raise EmbeddingError

    await document.sql("UPDATE ingestion_jobs SET max_attempts = 1 WHERE version_id = :v")
    await run_job(replace(tools, embeddings=Looking()), await next_job(tools))
    assert (seen[0]["status"], seen[0]["stage"]) == ("processing", "embed")
    job = f"{acme.path}/jobs/{seen[0]['job_id']}"
    failed = (await viewer.call("GET", job, expect=200)).json()
    assert (failed["status"], failed["last_error_code"]) == ("dead", "embedding_unavailable")

    await viewer.call("POST", f"{job}/retry", expect=403)
    outsider = globex["owner"]
    for path in (job, job.replace(acme.path, globex.path)):
        await outsider.call("GET", path, expect=404)
        await outsider.call("POST", f"{path}/retry", expect=404)

    answers = await asyncio.gather(*(member.call("POST", f"{job}/retry") for _ in range(3)))
    assert sorted(a.status_code for a in answers) == [202, 409, 409]
    [again] = [a.json() for a in answers if a.status_code == 202]
    shown = (await viewer.call("GET", page, expect=200)).json()["latest_version"]
    assert (shown["status"], shown["error_code"], shown["job_id"]) == ("queued", None, again["id"])

    await run_job(tools, await next_job(tools))
    shown = (await viewer.call("GET", page, expect=200)).json()["latest_version"]
    assert (shown["status"], shown["stage"]) == ("ready", None)
    refused = await member.call("POST", f"{acme.path}/jobs/{again['id']}/retry", expect=409)
    assert refused.json()["error"]["code"] == "job_not_failed"


async def test_a_private_documents_job_is_hidden(tools: Tools, acme: Org) -> None:
    collection = await create_collection(acme, visibility="private")
    await upload_document(acme, acme["member"], collection)
    job = f"{acme.path}/jobs/{(await next_job(tools)).id}"
    await acme["member"].call("GET", job, expect=200)
    for role in ("owner", "admin", "viewer"):
        await acme[role].call("GET", job, expect=404)
        await acme[role].call("POST", f"{job}/retry", expect=404)
