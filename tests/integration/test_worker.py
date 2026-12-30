import asyncio
import os
import signal
import sys
from pathlib import Path

from support import storage_settings


async def start(cwd: Path, url: str) -> asyncio.subprocess.Process:
    env = {k: v for k, v in os.environ.items() if k != "WORKER_DATABASE_URL"}
    storage = storage_settings()
    env |= {
        "S3_ENDPOINT_URL": storage.s3_endpoint_url,
        "S3_BUCKET": storage.s3_bucket,
        "S3_ACCESS_KEY_ID": storage.s3_access_key_id.get_secret_value(),
        "S3_SECRET_ACCESS_KEY": storage.s3_secret_access_key.get_secret_value(),
    }
    if url:
        env["WORKER_DATABASE_URL"] = url
    return await asyncio.create_subprocess_exec(
        sys.executable, "-m", "worker.main", cwd=cwd, env=env, stderr=asyncio.subprocess.PIPE
    )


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
