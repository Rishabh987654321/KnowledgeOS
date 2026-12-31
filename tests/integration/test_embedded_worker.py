"""The free demo has one server, so the API also reads the documents."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import worker.main
from documents import handbook_pdf
from fastapi import FastAPI
from support import (
    TEST_BUCKET,
    Org,
    client_for,
    create_collection,
    create_org,
    create_test_app,
    upload_document,
)


@pytest.fixture
def one_server(
    migrated: dict[str, str],
    clean_database: None,
    monkeypatch: pytest.MonkeyPatch,
) -> FastAPI:
    monkeypatch.setenv("WORKER_DATABASE_URL", migrated["WORKER_DATABASE_URL"])
    monkeypatch.setenv("EMBEDDING_PROVIDER", "fake")
    monkeypatch.setenv("S3_BUCKET", TEST_BUCKET)
    monkeypatch.setenv("PARSER_MEMORY_MB", "200")
    monkeypatch.setattr(worker.main, "RESTART_SECONDS", 0.1)
    return create_test_app(migrated["DATABASE_URL"], embedded_worker=True)


@pytest.fixture
async def client(one_server: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(one_server) as opened:
        yield opened


async def until_ready(org: Org) -> None:
    async with asyncio.timeout(30):
        while True:
            listed = await org["member"].call("GET", f"{org.path}/documents", expect=200)
            (document,) = listed.json()["items"]
            if document["latest_version"]["status"] == "ready":
                return
            await asyncio.sleep(0.2)


async def upload(org: Org) -> None:
    collection = await create_collection(org)
    await upload_document(
        org, org["member"], collection, filename="handbook.pdf", content=handbook_pdf()
    )


async def test_it_reads_documents(client: httpx.AsyncClient) -> None:
    org = await create_org(client, "acme")
    await upload(org)
    await until_ready(org)


async def test_the_api_outlives_its_worker(
    one_server: FastAPI, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    starts = 0
    real = worker.main.run

    async def fails_at_first(*args: Any) -> None:
        nonlocal starts
        starts += 1
        if starts < 3:
            raise RuntimeError("hunter2")
        await real(*args)

    monkeypatch.setattr(worker.main, "run", fails_at_first)
    async with client_for(one_server) as client:
        org = await create_org(client, "acme")
        await upload(org)
        await until_ready(org)
    assert starts == 3
    assert "hunter2" not in caplog.text


async def test_a_missing_worker_setting_stops_the_start(
    migrated: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)  # away from the developer's .env
    monkeypatch.delenv("WORKER_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit):
        create_test_app(migrated["DATABASE_URL"], embedded_worker=True)
    assert "WORKER_DATABASE_URL is missing" in capsys.readouterr().err
