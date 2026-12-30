import asyncio
import os
import signal
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest
from knowledgeos_db import create_session_factory, tenant_session
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import Org, create_collection, storage_settings, upload_document

STARTED: list[asyncio.subprocess.Process] = []


async def start(cwd: Path, url: str) -> asyncio.subprocess.Process:
    env = {k: v for k, v in os.environ.items() if k != "WORKER_DATABASE_URL"}
    storage = storage_settings()
    env |= {
        "EMBEDDING_PROVIDER": "fake",
        "S3_ENDPOINT_URL": storage.s3_endpoint_url,
        "S3_BUCKET": storage.s3_bucket,
        "S3_ACCESS_KEY_ID": storage.s3_access_key_id.get_secret_value(),
        "S3_SECRET_ACCESS_KEY": storage.s3_secret_access_key.get_secret_value(),
    }
    if url:
        env["WORKER_DATABASE_URL"] = url
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "worker.main", cwd=cwd, env=env, stderr=asyncio.subprocess.PIPE
    )
    STARTED.append(process)
    return process


@pytest.fixture(autouse=True)
async def no_worker_left_behind() -> AsyncIterator[None]:
    """A failed test must not leave one running: it would take jobs from the tests after it."""
    yield
    while STARTED:
        process = STARTED.pop()
        if process.returncode is None:
            process.kill()
            await process.communicate()


async def test_starts_and_stops_cleanly(migrated: dict[str, str], tmp_path: Path) -> None:
    process = await start(tmp_path, migrated["WORKER_DATABASE_URL"])
    assert process.stderr
    async with asyncio.timeout(20):
        assert b"worker started" in await process.stderr.readline()
        process.send_signal(signal.SIGTERM)
        assert b"worker stopped" in await process.stderr.read()
        assert await process.wait() == 0


async def test_database_down_exits_without_leaking_the_url(tmp_path: Path) -> None:
    url = "postgresql+asyncpg://knowledgeos_worker:hunter2@127.0.0.1:1/x"
    process = await start(tmp_path, url)
    async with asyncio.timeout(20):
        _, stderr = await process.communicate()
    assert process.returncode == 1
    assert b"database not reachable" in stderr
    assert b"hunter2" not in stderr


async def test_missing_variable_is_named(tmp_path: Path) -> None:
    process = await start(tmp_path, "")
    async with asyncio.timeout(20):
        _, stderr = await process.communicate()
    assert process.returncode == 1
    assert b"WORKER_DATABASE_URL is missing" in stderr


async def test_killed_in_the_middle_of_a_document(
    acme: Org,
    migrated: dict[str, str],
    worker_engine: AsyncEngine,
    tmp_path: Path,
) -> None:
    """kill -9 on the real process, then a new worker takes over."""
    text_file = " ".join(f"Rule {n} says staff must follow step {n}." for n in range(20_000))
    await upload_document(
        acme,
        acme["member"],
        await create_collection(acme),
        filename="long.txt",
        content=text_file.encode(),
    )
    sessions = create_session_factory(worker_engine)

    async def job() -> tuple[str, str | None, UUID, UUID]:
        async with sessions() as session:
            row = await session.execute(
                text("SELECT status, stage, tenant_id, version_id FROM ingestion_jobs")
            )
            status, stage, tenant, version = row.one()
            return status, stage, tenant, version

    async def chunks(tenant: UUID) -> tuple[int, int]:
        async with tenant_session(sessions, tenant_id=tenant) as session:
            row = await session.execute(
                text("SELECT count(*), count(DISTINCT chunk_index) FROM chunks")
            )
            total, unique = row.one()
            return total, unique

    async with asyncio.timeout(50):
        first = await start(tmp_path, migrated["WORKER_DATABASE_URL"])
        while (await job())[1] is None:  # noqa: ASYNC110 -- the change is in another process
            await asyncio.sleep(0.01)
        first.kill()
        await first.communicate()
        status, _, tenant, _ = await job()
        assert status == "running"
        assert await chunks(tenant) == (0, 0)

        async with tenant_session(sessions, tenant_id=tenant) as session:
            await session.execute(text("UPDATE ingestion_jobs SET lease_expires_at = now()"))
        second = await start(tmp_path, migrated["WORKER_DATABASE_URL"])
        while (await job())[0] != "succeeded":  # noqa: ASYNC110
            await asyncio.sleep(0.1)
        second.send_signal(signal.SIGTERM)
        await second.communicate()
        assert second.returncode == 0
    total, unique = await chunks(tenant)
    assert total == unique > 100
