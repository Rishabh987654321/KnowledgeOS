"""Who can see and change collections and documents, through the API."""

from uuid import UUID, uuid4

import httpx
import pytest
from knowledgeos_db import create_session_factory, tenant_session
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import (
    PDF,
    Org,
    Person,
    complete,
    create_collection,
    join,
    put_file,
    start_upload,
    upload_document,
)


async def names(org: Org, person: Person, path: str) -> set[str]:
    response = await person.call("GET", f"{org.path}/{path}", expect=200)
    return {item["id"] for item in response.json()["items"]}


async def test_another_tenants_ids_do_not_exist(acme: Org, globex: Org) -> None:
    collection = await create_collection(acme)
    upload = await upload_document(acme, acme["member"], collection)
    document, version = upload["document_id"], upload["version_id"]
    outsider = globex["owner"]
    for path in (acme.path, globex.path):  # someone else's workspace, then real IDs in their own
        for method, url, body in (
            ("GET", f"collections/{collection}", None),
            ("PATCH", f"collections/{collection}", {"name": "x"}),
            ("DELETE", f"collections/{collection}", None),
            ("GET", f"collections/{collection}/members", None),
            ("PUT", f"collections/{collection}/members/{uuid4()}", {"access_level": "read"}),
            ("DELETE", f"collections/{collection}/members/{uuid4()}", None),
            ("GET", f"documents/{document}", None),
            ("GET", f"documents/{document}/versions", None),
            ("GET", f"documents/{document}/download-url", None),
            ("POST", f"documents/uploads/{version}/complete", None),
            (
                "POST",
                "documents/uploads",
                {"collection_id": collection, "filename": "a.pdf", "size_bytes": 5},
            ),
        ):
            await outsider.call(method, f"{path}/{url}", json=body, expect=404)
    assert await names(globex, outsider, "documents") == set()
    assert await names(globex, outsider, f"documents?collection_id={collection}") == set()


async def test_private_collection_is_invisible_without_access(acme: Org) -> None:
    collection = await create_collection(acme, visibility="private")
    upload = await upload_document(acme, acme["member"], collection)
    document = upload["document_id"]
    assert document in await names(acme, acme["member"], "documents")
    for role in ("owner", "admin", "viewer"):
        person = acme[role]
        assert collection not in await names(acme, person, "collections")
        for query in ("documents", f"documents?collection_id={collection}", "documents?q=report"):
            assert await names(acme, person, query) == set()
        for url in (
            f"collections/{collection}",
            f"documents/{document}",
            f"documents/{document}/versions",
            f"documents/{document}/download-url",
            f"documents/{document}/download-url?version_id={upload['version_id']}",
        ):
            await person.call("GET", f"{acme.path}/{url}", expect=404)
        await start_upload(acme, person, collection, expect=404)
        await person.call(
            "PATCH", f"{acme.path}/collections/{collection}", json={"name": "x"}, expect=404
        )
        await person.call("DELETE", f"{acme.path}/collections/{collection}", expect=404)


async def test_admin_has_to_grant_themselves_access_and_it_is_audited(
    acme: Org, app_engine: AsyncEngine
) -> None:
    collection = await create_collection(acme, name="Salaries", visibility="private")
    admin = acme["admin"]
    listed = await admin.call("GET", f"{acme.path}/collections/private", expect=200)
    assert [set(item) for item in listed.json()["items"]] == [
        {"id", "name", "created_by_email", "access", "created_at"}
    ]
    for role in ("member", "viewer"):
        await acme[role].call("GET", f"{acme.path}/collections/private", expect=403)
    me = await admin.id()
    path = f"{acme.path}/collections/{collection}/members/{me}"
    await admin.call("PUT", path, json={"access_level": "read"}, expect=204)
    await admin.call("GET", f"{acme.path}/collections/{collection}", expect=200)
    async with tenant_session(create_session_factory(app_engine), user_id=UUID(me)) as session:
        tenant = await session.scalar(text("SELECT id FROM organizations"))
    async with tenant_session(create_session_factory(app_engine), tenant_id=tenant) as session:
        logged = await session.execute(
            text(
                "SELECT actor_id::text, target_id::text, metadata FROM audit_logs"
                " WHERE action = 'collection.access_granted'"
            )
        )
        assert [tuple(row) for row in logged] == [
            (me, collection, {"user_id": me, "level": "read"})
        ]
    await admin.call("DELETE", path, expect=204)
    await admin.call("GET", f"{acme.path}/collections/{collection}", expect=404)


async def test_losing_access_applies_to_the_next_request(acme: Org) -> None:
    collection = await create_collection(acme, visibility="private")
    upload = await upload_document(acme, acme["member"], collection)
    viewer, manager = acme["viewer"], acme["member"]
    path = f"{acme.path}/collections/{collection}/members/{await viewer.id()}"
    document = f"{acme.path}/documents/{upload['document_id']}"
    await manager.call("PUT", path, json={"access_level": "read"}, expect=204)
    await viewer.call("GET", f"{document}/download-url", expect=200)
    await manager.call("DELETE", path, expect=204)
    await viewer.call("GET", document, expect=404)
    await viewer.call("GET", f"{document}/download-url", expect=404)


async def test_removed_member_loses_private_access_for_good(acme: Org) -> None:
    collection = await create_collection(acme, "admin", visibility="private")
    member = acme["member"]
    member_id = await member.id()
    await acme["admin"].call(
        "PUT",
        f"{acme.path}/collections/{collection}/members/{member_id}",
        json={"access_level": "write"},
        expect=204,
    )
    await acme["owner"].call("DELETE", f"{acme.path}/members/{member_id}", expect=204)
    await member.call("GET", f"{acme.path}/collections/{collection}", expect=404)
    await join(acme.path, acme["owner"], member, "member")
    await member.call("GET", f"{acme.path}/collections/{collection}", expect=404)


@pytest.mark.parametrize("level", ["read", "write", "manage"])
async def test_viewer_never_writes(acme: Org, level: str) -> None:
    viewer = acme["viewer"]
    await viewer.call("POST", f"{acme.path}/collections", json={"name": "x"}, expect=403)
    shared = await create_collection(acme)
    private = await create_collection(acme, visibility="private")
    await acme["member"].call(
        "PUT",
        f"{acme.path}/collections/{private}/members/{await viewer.id()}",
        json={"access_level": level},
        expect=204,
    )
    for collection in (shared, private):
        path = f"{acme.path}/collections/{collection}"
        assert (await viewer.call("GET", path, expect=200)).json()["access"] == "read"
        await viewer.call("PATCH", path, json={"name": "x"}, expect=403)
        await viewer.call("DELETE", path, expect=403)
        await viewer.call("GET", f"{path}/members", expect=403)
        await start_upload(acme, viewer, collection, expect=403)


async def test_write_access_is_not_manage(acme: Org) -> None:
    collection = await create_collection(acme, "admin")
    member, path = acme["member"], f"{acme.path}/collections/{collection}"
    await start_upload(acme, member, collection)
    await member.call("PATCH", path, json={"visibility": "private"}, expect=403)
    await member.call("DELETE", path, expect=403)
    me = await member.id()
    await member.call("PUT", f"{path}/members/{me}", json={"access_level": "manage"}, expect=403)


async def test_access_cannot_be_given_to_outsiders(acme: Org, globex: Org) -> None:
    collection = await create_collection(acme)
    outsider = await globex["owner"].id()
    await acme["member"].call(
        "PUT",
        f"{acme.path}/collections/{collection}/members/{outsider}",
        json={"access_level": "read"},
        expect=404,
    )


async def test_a_private_name_is_not_revealed_by_a_clash(acme: Org) -> None:
    await create_collection(acme, name="Layoffs", visibility="private")
    await create_collection(acme, "admin", name="layoffs")  # no hint that the name is in use
    clash = await acme["owner"].call(
        "POST", f"{acme.path}/collections", json={"name": "LAYOFFS"}, expect=409
    )
    assert clash.json()["error"]["code"] == "name_taken"


async def test_only_the_uploader_can_finish_an_upload(acme: Org) -> None:
    collection = await create_collection(acme)
    upload = await start_upload(acme, acme["member"], collection)
    assert await put_file(upload, PDF) == 200
    await complete(acme, acme["admin"], upload, expect=404)
    await complete(acme, acme["member"], upload)


async def test_access_lost_during_an_upload_stops_it(acme: Org) -> None:
    collection = await create_collection(acme, "admin", visibility="private")
    member = acme["member"]
    path = f"{acme.path}/collections/{collection}/members/{await member.id()}"
    await acme["admin"].call("PUT", path, json={"access_level": "write"}, expect=204)
    upload = await start_upload(acme, member, collection)
    assert await put_file(upload, PDF) == 200
    await acme["admin"].call("PUT", path, json={"access_level": "read"}, expect=204)
    await complete(acme, member, upload, expect=403)


async def test_file_is_private_and_a_checked_file_cannot_be_swapped(acme: Org) -> None:
    collection = await create_collection(acme)
    upload = await upload_document(acme, acme["member"], collection)
    # The upload link still works for a while, but no longer reaches the accepted file.
    assert await put_file(upload, b"%PDF-1.7\nHELLO") == 200
    link = await acme["viewer"].call(
        "GET", f"{acme.path}/documents/{upload['document_id']}/download-url", expect=200
    )
    async with httpx.AsyncClient() as browser:
        found = await browser.get(link.json()["url"])
        assert found.content == PDF
        assert found.headers["content-disposition"].startswith("attachment")
        assert found.headers["content-type"] == "application/octet-stream"
        assert (await browser.get(link.json()["url"].split("?")[0])).status_code == 403
        assert (await browser.get(upload["upload_url"].split("?")[0])).status_code == 403
