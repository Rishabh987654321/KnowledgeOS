"""Tests use the knowledgeos_test database, never the development one."""

import os
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from documents import handbook_pdf
from dotenv import dotenv_values
from knowledgeos_common.scanner import NoScanner
from knowledgeos_common.storage import S3Storage, open_storage
from knowledgeos_db import create_engine, create_session_factory
from knowledgeos_rag.embeddings import FakeEmbeddings
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import (
    Org,
    client_for,
    create_collection,
    create_org,
    create_test_app,
    storage_settings,
    upload_document,
)
from worker.ingest import Tools
from worker.queue import claim
from worker.runner import run_job

ROOT = Path(__file__).resolve().parent.parent
# Another name lets two halves of the suite run at the same time.
TEST_DATABASE = os.environ.get("TEST_DATABASE", "knowledgeos_test")
assert TEST_DATABASE.startswith("knowledgeos_test")
URL_NAMES = ("DATABASE_URL", "WORKER_DATABASE_URL", "MIGRATION_DATABASE_URL")


@pytest.fixture(scope="session")
def database_urls() -> dict[str, str]:
    values = {**dotenv_values(ROOT / ".env"), **os.environ}
    urls = {}
    for name in URL_NAMES:
        value = values.get(name)
        assert value, f"{name} is missing: run make setup"
        url = make_url(value).set(database=TEST_DATABASE)
        urls[name] = url.render_as_string(hide_password=False)
    return urls


def alembic(urls: dict[str, str], *args: str) -> None:
    subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", "-c", "apps/api/alembic.ini", *args],
        cwd=ROOT,
        env={**os.environ, **urls},
        check=True,
        timeout=60,
    )


@pytest.fixture(scope="session")
def migrated(database_urls: dict[str, str]) -> Iterator[dict[str, str]]:
    """Also proves that every migration can be undone and applied again."""
    alembic(database_urls, "upgrade", "head")
    alembic(database_urls, "downgrade", "base")
    alembic(database_urls, "upgrade", "head")
    yield database_urls


async def _engine(url: str) -> AsyncIterator[AsyncEngine]:
    # One connection, so every session in a test reuses the same one.
    engine = create_engine(url, pool_size=1)
    yield engine
    await engine.dispose()


@pytest.fixture
async def app_engine(migrated: dict[str, str]) -> AsyncIterator[AsyncEngine]:
    async for engine in _engine(migrated["DATABASE_URL"]):
        yield engine


@pytest.fixture
async def worker_engine(migrated: dict[str, str]) -> AsyncIterator[AsyncEngine]:
    async for engine in _engine(migrated["WORKER_DATABASE_URL"]):
        yield engine


@pytest.fixture
async def owner_engine(migrated: dict[str, str]) -> AsyncIterator[AsyncEngine]:
    async for engine in _engine(migrated["MIGRATION_DATABASE_URL"]):
        yield engine


@pytest.fixture
def role_engine(request: pytest.FixtureRequest) -> AsyncEngine:
    """The engine named by an indirect parameter, resolved before the test's loop is running."""
    engine: AsyncEngine = request.getfixturevalue(request.param)
    return engine


@pytest.fixture
async def clean_database(owner_engine: AsyncEngine) -> AsyncIterator[None]:
    yield
    async with owner_engine.begin() as connection:
        await connection.execute(
            text("TRUNCATE users, organizations, provider_daily_usage, contact_messages CASCADE"),
        )


@pytest.fixture
async def api(migrated: dict[str, str], clean_database: None) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(create_test_app(migrated["DATABASE_URL"])) as client:
        yield client


@pytest.fixture
async def storage() -> AsyncIterator[S3Storage]:
    async with open_storage(storage_settings()) as opened:
        yield opened


@pytest.fixture
async def acme(api: httpx.AsyncClient) -> Org:
    return await create_org(api, "acme")


@pytest.fixture
async def globex(api: httpx.AsyncClient) -> Org:
    return await create_org(api, "globex")


@pytest.fixture
async def handbook(acme: Org, worker_engine: AsyncEngine, storage: S3Storage) -> str:
    """Indexed, in a private collection that only acme's member may read. Returns its ID."""
    collection = await create_collection(acme, visibility="private")
    await upload_document(
        acme, acme["member"], collection, filename="handbook.pdf", content=handbook_pdf()
    )
    sessions = create_session_factory(worker_engine)
    job = await claim(sessions)
    assert job
    await run_job(Tools(sessions, storage, FakeEmbeddings(), NoScanner()), job)
    return collection
