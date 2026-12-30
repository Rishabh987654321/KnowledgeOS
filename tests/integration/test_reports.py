"""The usage numbers and the audit log, for owners and admins."""

from typing import Any
from uuid import UUID

from knowledgeos_db import create_session_factory, tenant_session
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import MAX_DOCUMENTS, PDF, Org, create_collection, upload_document


async def usage(org: Org) -> dict[str, Any]:
    body: dict[str, Any] = (await org["admin"].call("GET", f"{org.path}/usage", expect=200)).json()
    return body


async def test_usage_adds_up_per_day(acme: Org, globex: Org, owner_engine: AsyncEngine) -> None:
    empty = await usage(acme)
    assert len(empty["days"]) == 30
    assert empty["questions_today"]["used"] == empty["documents"]["used"] == 0
    await upload_document(acme, acme["member"], await create_collection(acme))
    member = UUID(await acme["member"].id())
    for org, tokens in ((acme, 10), (globex, 999)):
        sessions = create_session_factory(owner_engine)
        async with tenant_session(sessions, user_id=UUID(await org["owner"].id())) as session:
            tenant = await session.scalar(text("SELECT tenant_id FROM organization_members"))
        async with tenant_session(sessions, tenant_id=tenant) as session:
            for kind, ago in (
                ("chat", 0),
                ("chat", 0),
                ("embedding", 0),
                ("chat", 29),
                ("chat", 30),
            ):
                await session.execute(
                    text(
                        "INSERT INTO usage_events (tenant_id, user_id, kind, provider, model,"
                        " input_tokens, output_tokens, created_at) VALUES (:t, :u, :k, 'p', 'm',"
                        " :n, 1, date_trunc('day', now(), 'UTC') - make_interval(days => :ago))"
                    ),
                    {"t": tenant, "u": member, "k": kind, "n": tokens, "ago": ago},
                )
    found = await usage(acme)
    assert found["days"][-1] | {"day": ""} == {
        "day": "",
        "questions": 2,
        "answer_tokens": 22,
        "search_tokens": 11,
    }
    assert found["days"][0]["questions"] == 1  # midnight belongs to the day it starts
    assert sum(day["questions"] for day in found["days"]) == 3  # the 30th day ago is outside
    assert found["questions_today"]["used"] == 2
    assert found["documents"] == {"used": 1, "limit": MAX_DOCUMENTS}
    assert found["stored_bytes"] == len(PDF)


async def test_the_audit_log_says_who_did_what(acme: Org, globex: Org) -> None:
    member, admin = acme["member"], acme["admin"]
    secret = await create_collection(acme, name="Salaries", visibility="private")
    hidden = await upload_document(acme, member, secret, filename="Pay cuts.pdf")
    shared = await create_collection(acme, name="Rules")
    shown = await upload_document(acme, member, shared, filename="Leave.pdf")
    await member.call("DELETE", f"{acme.path}/documents/{shown['document_id']}", expect=202)
    viewer = await acme["viewer"].id()
    await member.call(
        "PUT",
        f"{acme.path}/collections/{secret}/members/{viewer}",
        json={"access_level": "read"},
        expect=204,
    )

    async def logs(query: str = "") -> Any:
        return (await admin.call("GET", f"{acme.path}/audit-logs{query}", expect=200)).json()

    everything = await admin.call("GET", f"{acme.path}/audit-logs?limit=100", expect=200)
    assert "Pay cuts" not in everything.text  # the admin can't open it
    assert "globex" not in everything.text
    items = everything.json()["items"]
    assert [item["created_at"] for item in items] == sorted(
        (item["created_at"] for item in items), reverse=True
    )
    granted = items[0]
    assert (granted["action"], granted["actor_email"], granted["target_name"]) == (
        "collection.access_granted",
        member.email,
        "Salaries",
    )
    assert granted["details"] == {"level": "read", "person": acme["viewer"].email}

    documents = (await logs("?area=document"))["items"]
    assert [(item["action"], item["target_name"]) for item in documents] == [
        ("document.deleted", None),
        ("document.uploaded", None),
        ("document.uploaded", None),
    ]
    assert documents[-1]["target_id"] == hidden["document_id"]
    # Someone who can read it sees its name.
    await admin.call(
        "PUT",
        f"{acme.path}/collections/{secret}/members/{await admin.id()}",
        json={"access_level": "read"},
        expect=204,
    )
    assert (await logs("?area=document"))["items"][-1]["target_name"] == "Pay cuts"

    first = await logs("?limit=2")
    second = await logs(f"?limit=2&cursor={first['next_cursor']}")
    assert len({item["id"] for item in first["items"] + second["items"]}) == 4


async def test_the_dashboard_counts_only_what_its_reader_may_open(
    acme: Org, globex: Org, owner_engine: AsyncEngine
) -> None:
    async def counts(org: Org, role: str) -> dict[str, int]:
        response = await org[role].call("GET", f"{org.path}/dashboard", expect=200)
        found: dict[str, int] = response.json()["documents"]
        return {status: count for status, count in found.items() if count}

    shared = await create_collection(acme)
    private = await create_collection(acme, visibility="private")
    await upload_document(acme, acme["member"], shared)
    broken = await upload_document(acme, acme["member"], private)
    async with owner_engine.begin() as connection:
        await connection.execute(text("ALTER TABLE document_versions NO FORCE ROW LEVEL SECURITY"))
        await connection.execute(
            text("UPDATE document_versions SET status = 'failed' WHERE document_id = :id"),
            {"id": broken["document_id"]},
        )
        await connection.execute(text("ALTER TABLE document_versions FORCE ROW LEVEL SECURITY"))
    assert await counts(acme, "member") == {"queued": 1, "failed": 1}
    assert await counts(acme, "viewer") == {"queued": 1}
    assert await counts(acme, "owner") == {"queued": 1}  # owners don't see private files either
    assert await counts(globex, "owner") == {}
    await acme["member"].call(
        "DELETE", f"{acme.path}/documents/{broken['document_id']}", expect=202
    )
    assert await counts(acme, "member") == {"queued": 1}
