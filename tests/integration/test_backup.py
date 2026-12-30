"""A backup is only one once it has been restored and used."""

import asyncio
import json
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from conftest import TEST_DATABASE
from knowledgeos_common.storage import S3Storage, s3_client
from knowledgeos_db import create_engine
from sqlalchemy import make_url, text
from support import ROOT, TEST_BUCKET, Org, Person, client_for, create_test_app, storage_settings

QUESTION = "How many working days of annual leave do employees receive?"


async def backup(*arguments: str, expect: int = 0) -> str:
    done = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "scripts/backup.py", *arguments],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert done.returncode == expect, done.stderr[-2000:]
    return done.stdout + done.stderr


@pytest.fixture
async def elsewhere() -> AsyncIterator[str]:
    """Names for a database and a bucket that don't exist yet. Both are removed afterwards."""
    name = f"knowledgeos-restored-{uuid4().hex[:8]}"
    yield name
    async with s3_client(storage_settings()) as client:
        storage = S3Storage(client, name)
        async for page in storage.list_files():
            for file in page:
                await storage.delete(file.key)
        await client.delete_bucket(Bucket=name)
    command = [
        "docker",
        "compose",
        "exec",
        "-T",
        "db",
        "dropdb",
        "-U",
        "postgres",
        "--if-exists",
        "--force",
    ]
    await asyncio.to_thread(
        subprocess.run, [*command, "--if-exists", "--force", name], cwd=ROOT, check=True
    )


async def test_a_restored_backup_works_and_keeps_secrets(
    acme: Org, globex: Org, handbook: str, migrated: dict[str, str], elsewhere: str, tmp_path: Path
) -> None:
    member = acme["member"]
    [document] = (await member.call("GET", f"{acme.path}/documents", expect=200)).json()["items"]
    original = await download(acme, member, document["id"])
    await backup(
        "create", "--database", TEST_DATABASE, "--bucket", TEST_BUCKET, "--to", str(tmp_path)
    )
    [folder] = tmp_path.iterdir()
    assert folder.stat().st_mode & 0o077 == 0  # nobody else on this computer can read it
    manifest = json.loads((folder / "manifest.json").read_text())
    assert (len(manifest["files"]), manifest["missing"]) == (2, [])
    # What happens after the backup is not in it.
    await member.call("DELETE", f"{acme.path}/documents/{document['id']}", expect=202)

    to = ("--database", elsewhere, "--bucket", elsewhere)
    restored = await backup("restore", str(folder), *to)
    assert "differ" not in restored
    assert "already exists" in await backup("restore", str(folder), *to, expect=1)

    url = make_url(migrated["DATABASE_URL"]).set(database=elsewhere)
    app = create_test_app(url.render_as_string(hide_password=False))
    app.state.settings.__dict__["s3_bucket"] = elsewhere
    async with client_for(app) as client:
        there = Org(acme.slug, {role: Person(client, acme[role].email) for role in acme.people})
        assert await download(there, there["member"], document["id"]) == original
        chat = await there["member"].call("POST", f"{acme.path}/conversations", expect=201)
        answer = await there["member"].call(
            "POST",
            f"{acme.path}/conversations/{chat.json()['id']}/messages/stream",
            json={"client_message_id": str(uuid4()), "message": QUESTION},
            expect=200,
        )
        assert "twenty working days" in answer.text
        # The rules came back with the data: a private document stays private, and so do tenants.
        listed = await there["owner"].call("GET", f"{acme.path}/documents", expect=200)
        assert listed.json()["items"] == []
        stranger = Person(client, globex["owner"].email)
        await stranger.call("GET", f"{acme.path}/documents", expect=404)
    engine = create_engine(url.render_as_string(hide_password=False))
    try:
        async with engine.connect() as connection:
            assert await connection.scalar(text("SELECT count(*) FROM documents")) == 0
            forced = await connection.scalar(
                text("SELECT count(*) FROM pg_class WHERE relforcerowsecurity")
            )
    finally:
        await engine.dispose()
    assert forced
    assert forced >= 14


async def download(org: Org, person: Person, document_id: str) -> bytes:
    found = await person.call("GET", f"{org.path}/documents/{document_id}/download-url", expect=200)
    async with httpx.AsyncClient() as browser:
        response = await browser.get(found.json()["url"])
    assert response.status_code == 200
    return response.content


async def test_a_damaged_backup_is_refused(tmp_path: Path) -> None:
    (tmp_path / "database.dump").write_bytes(b"half of it")
    (tmp_path / "manifest.json").write_text(json.dumps({"database_sha256": "0" * 64}))
    said = await backup(
        "restore", str(tmp_path), "--database", "never-made", "--bucket", "never-made", expect=1
    )
    assert "damaged" in said
