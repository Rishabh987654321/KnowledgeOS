"""Upgrading a database that people have used since an early version loses nothing."""

import asyncio
import hashlib
import json
import subprocess
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from conftest import alembic
from knowledgeos_common.storage import version_prefix
from knowledgeos_rag.embeddings import FakeEmbeddings
from sqlalchemy import make_url
from support import ROOT, Org, Person, client_for, create_test_app, subject

PSQL = ["docker", "compose", "exec", "-T", "db", "psql", "-U", "postgres", "-qAt"]
FACT = "Employees receive twenty days of annual leave."
QUESTION = "How many days of annual leave do employees receive?"
ROLES = ("owner", "admin", "member", "viewer")


def psql(database: str, sql: str) -> str:
    """As the administrator: this fills tables as they were before the code could."""
    done = subprocess.run(
        [*PSQL, "-v", "ON_ERROR_STOP=1", "-d", database],
        cwd=ROOT,
        input=sql,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.fixture
async def old(database_urls: dict[str, str]) -> AsyncIterator[dict[str, str]]:
    """An empty database of its own, before any migration."""
    name = f"knowledgeos-old-{uuid4().hex[:8]}"
    await asyncio.to_thread(psql, "postgres", f'CREATE DATABASE "{name}"')
    await asyncio.to_thread(psql, name, "\\i /bootstrap.sql")
    yield {
        key: make_url(url).set(database=name).render_as_string(hide_password=False)
        for key, url in database_urls.items()
    }
    await asyncio.to_thread(psql, "postgres", f'DROP DATABASE "{name}" WITH (FORCE)')


def snapshot(database: str) -> dict[str, list[dict[str, Any]]]:
    """Every row of every table."""
    tables = psql(
        database,
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        " AND tablename <> 'alembic_version'",
    ).split()
    found = {}
    for table in tables:
        rows = psql(database, f'SELECT row_to_json(t) FROM "{table}" t').splitlines()  # noqa: S608
        found[table] = [json.loads(row) for row in rows]
    return found


def lost(
    before: dict[str, list[dict[str, Any]]], after: dict[str, list[dict[str, Any]]]
) -> list[str]:
    """Rows of `before` that no row of `after` still contains. New columns don't matter."""
    return [
        f"{table}: {row}"
        for table, rows in before.items()
        for row in rows
        if not any(all(new.get(k) == v for k, v in row.items()) for new in after[table])
    ]


def quoted(value: object) -> str:
    return "NULL" if value is None else "'" + str(value).replace("'", "''") + "'"


def insert(table: str, **values: object) -> str:
    return (
        f"INSERT INTO {table} ({', '.join(values)})"  # noqa: S608
        f" VALUES ({', '.join(quoted(value) for value in values.values())});"
    )


async def test_a_used_database_upgrades_without_losing_anything(old: dict[str, str]) -> None:
    database = make_url(old["MIGRATION_DATABASE_URL"]).database or ""
    tenant, other, collection, document, version, section, chunk = (uuid4() for _ in range(7))
    people = {role: uuid4() for role in ROLES}
    conversation, question, answer = uuid4(), uuid4(), uuid4()
    content = f"# Leave\n\n{FACT}".encode()
    [vector] = await FakeEmbeddings().embed([f"Leave\n{FACT}"])
    mine: dict[str, UUID] = {"tenant_id": tenant}

    # What each version added, filled as soon as it existed.
    filled = {
        "0002": [
            *(
                insert(
                    "users",
                    id=id_,
                    auth_subject=subject(f"{role}@old.test"),
                    email=f"{role}@old.test",
                )
                for role, id_ in people.items()
            ),
            insert("organizations", id=tenant, name="Old Ltd", slug="old-ltd"),
            insert("organizations", id=other, name="Other Ltd", slug="other-ltd"),
            *(
                insert("organization_members", **mine, user_id=id_, role=role)
                for role, id_ in people.items()
            ),
            insert("audit_logs", **mine, actor_id=people["owner"], action="organization.created"),
            insert(
                "invitations",
                **mine,
                email="late@old.test",
                role="viewer",
                token_hash="0" * 64,
                invited_by=people["owner"],
                expires_at="2030-01-01",
            ),
        ],
        "0003": [
            insert("collections", **mine, id=collection, name="Rules", created_by=people["member"]),
            insert(
                "collection_members",
                **mine,
                collection_id=collection,
                user_id=people["member"],
                access_level="manage",
            ),
            "BEGIN;",
            insert(
                "documents",
                **mine,
                id=document,
                collection_id=collection,
                title="A name from before",
                current_version_id=version,
                uploaded_by=people["member"],
            ),
            insert(
                "document_versions",
                **mine,
                id=version,
                document_id=document,
                version_number=1,
                original_filename="leave.md",
                mime_type="text/markdown",
                size_bytes=len(content),
                storage_key=f"{version_prefix(tenant, document, version)}/original",
                content_hash=hashlib.sha256(content).hexdigest(),
                status="ready",
                uploaded_by=people["member"],
            ),
            "COMMIT;",
            insert(
                "ingestion_jobs",
                **mine,
                document_id=document,
                version_id=version,
                kind="ingest",
                status="succeeded",
            ),
        ],
        "0004": [
            insert(
                "parent_sections",
                **mine,
                id=section,
                version_id=version,
                section_index=0,
                section_path="{Leave}",
                content=FACT,
                token_count=10,
            ),
            insert(
                "chunks",
                **mine,
                id=chunk,
                version_id=version,
                parent_section_id=section,
                chunk_index=0,
                heading="Leave",
                content=FACT,
                token_count=10,
                embedding=vector,
                embedding_model="fake",
            ),
        ],
        "0005": [
            insert(
                "usage_events",
                **mine,
                user_id=people["member"],
                kind="chat",
                provider="p",
                model="m",
            ),
            insert("provider_daily_usage", provider="p", model="m", day="2026-12-30", requests=3),
            insert(
                "conversations", **mine, id=conversation, user_id=people["member"], title="Leave"
            ),
            insert(
                "messages",
                **mine,
                id=question,
                conversation_id=conversation,
                role="user",
                content=QUESTION,
                status="complete",
                client_message_id=uuid4(),
            ),
            insert(
                "messages",
                **mine,
                id=answer,
                conversation_id=conversation,
                role="assistant",
                content=f"{FACT} [S1]",
                status="complete",
                citation_status="verified",
                reply_to=question,
            ),
            insert(
                "message_citations",
                **mine,
                message_id=answer,
                source_label="S1",
                document_id=document,
                version_id=version,
                chunk_id=chunk,
                document_title="A name from before",
                snippet=FACT,
            ),
        ],
    }
    for revision, statements in filled.items():
        await asyncio.to_thread(alembic, old, "upgrade", revision)
        await asyncio.to_thread(psql, database, "\n".join(statements))
    before = await asyncio.to_thread(snapshot, database)
    assert all(before[table] for table in before if table != "tenant_domains"), before.keys()

    await asyncio.to_thread(alembic, old, "upgrade", "head")
    after = await asyncio.to_thread(snapshot, database)
    assert lost(before, after) == []
    assert {name: len(rows) for name, rows in before.items()} == {
        name: len(after[name]) for name in before
    }

    # And today's code works with it.
    async with client_for(create_test_app(old["DATABASE_URL"])) as client:
        org = Org("old-ltd", {role: Person(client, f"{role}@old.test") for role in ROLES})
        member = org["member"]
        [listed] = (await member.call("GET", f"{org.path}/documents", expect=200)).json()["items"]
        assert (listed["title"], listed["latest_version"]["status"]) == (
            "A name from before",
            "ready",
        )
        messages = f"{org.path}/conversations/{conversation}/messages"
        [reply, _] = (await member.call("GET", messages, expect=200)).json()["items"]
        assert reply["citations"][0]["snippet"] == FACT
        asked = await member.call(
            "POST",
            f"{messages}/stream",
            json={"client_message_id": str(uuid4()), "message": QUESTION},
            expect=200,
        )
        assert "twenty days" in asked.text
        await member.call("GET", "/orgs/other-ltd/documents", expect=404)
        await member.call("DELETE", f"{org.path}/documents/{document}", expect=202)
        assert (await org["admin"].call("GET", f"{org.path}/usage", expect=200)).json()["days"]
