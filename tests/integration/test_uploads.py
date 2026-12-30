"""Uploads against the real local storage container."""

import asyncio
import io
import zipfile
from uuid import UUID, uuid4

import httpx
import pytest
from app.repositories import documents, organizations
from knowledgeos_common.storage import (
    ObjectMissingError,
    S3Storage,
    StorageError,
    original_key,
    upload_key,
)
from knowledgeos_db import create_session_factory, tenant_session
from knowledgeos_db.models import Document, DocumentVersion
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import (
    MAX_DOCUMENTS,
    PDF,
    Org,
    complete,
    create_collection,
    put_file,
    start_upload,
    upload_document,
)
from worker.cleanup import remove_abandoned_uploads


async def tenant_of(engine: AsyncEngine, org: Org) -> UUID:
    async with tenant_session(
        create_session_factory(engine), user_id=UUID(await org["owner"].id())
    ) as session:
        tenant: UUID = (
            await session.scalars(
                text("SELECT id FROM organizations WHERE slug = :s"), {"s": org.slug}
            )
        ).one()
        return tenant


async def make_older(engine: AsyncEngine, org: Org, version_id: str, age: str) -> UUID:
    tenant = await tenant_of(engine, org)
    async with tenant_session(create_session_factory(engine), tenant_id=tenant) as session:
        await session.execute(
            text(
                "UPDATE document_versions SET created_at = now() - CAST(:age AS text)::interval"
                " WHERE id = :id"
            ),
            {"age": age, "id": UUID(version_id)},
        )
    return tenant


async def test_upload_is_stored_queued_and_listed(
    acme: Org, app_engine: AsyncEngine, storage: S3Storage
) -> None:
    collection = await create_collection(acme)
    upload = await start_upload(acme, acme["member"], collection, filename="../Q3 plan.pdf")
    assert "Q3" not in upload["upload_url"]
    assert await put_file(upload, PDF) == 200
    job = await complete(acme, acme["member"], upload)
    assert (job["kind"], job["status"]) == ("ingest", "queued")
    assert await complete(acme, acme["member"], upload) == job  # safe to repeat

    listed = await acme["viewer"].call("GET", f"{acme.path}/documents", expect=200)
    [document] = listed.json()["items"]
    assert document["title"] == "Q3 plan"
    assert document["latest_version"]["status"] == "queued"
    assert document["latest_version"]["original_filename"] == "Q3 plan.pdf"
    assert document["current_version_id"] is None
    versions = await acme["viewer"].call(
        "GET", f"{acme.path}/documents/{upload['document_id']}/versions", expect=200
    )
    assert [v["is_current"] for v in versions.json()] == [False]

    key = original_key(
        await tenant_of(app_engine, acme),
        UUID(upload["document_id"]),
        UUID(upload["version_id"]),
    )
    assert (await storage.head(key)).size == len(PDF)
    with pytest.raises(ObjectMissingError):
        await storage.head(upload_key(key))


async def test_storage_refuses_a_different_size_or_type(acme: Org) -> None:
    upload = await start_upload(acme, acme["member"], await create_collection(acme))
    assert await put_file(upload, PDF + b"more") == 403
    changed = {**upload, "headers": {"Content-Type": "text/html"}}
    assert await put_file(changed, PDF) == 403
    missing = await complete(acme, acme["member"], upload, expect=409)
    assert missing["error"]["code"] == "upload_missing"
    # The same upload can still be finished properly.
    assert await put_file(upload, PDF) == 200
    await complete(acme, acme["member"], upload)


async def test_a_fake_pdf_is_refused_and_forgotten(acme: Org) -> None:
    fake = b"<script>alert(1)</script>"
    member = acme["member"]
    upload = await start_upload(acme, member, await create_collection(acme), size=len(fake))
    assert await put_file(upload, fake) == 200
    refused = await complete(acme, member, upload, expect=415)
    assert refused["error"]["code"] == "unsupported_file_type"
    assert (await member.call("GET", f"{acme.path}/documents")).json()["items"] == []
    await complete(acme, member, upload, expect=404)


async def test_bad_requests_are_refused_before_storage(acme: Org) -> None:
    collection, member = await create_collection(acme), acme["member"]
    await start_upload(acme, member, collection, filename="run.exe", expect=415)
    too_big = await start_upload(acme, member, collection, size=1024 * 1024 + 1, expect=413)
    assert too_big["error"]["code"] == "file_too_large"
    await start_upload(acme, member, collection, size=0, expect=422)
    await start_upload(acme, member, collection, filename="..", expect=422)


async def test_uploads_started_together_cannot_pass_the_limit(
    acme: Org, app_engine: AsyncEngine
) -> None:
    """Another upload is halfway through taking the last place when this one starts."""
    collection, member = await create_collection(acme), acme["member"]
    for _ in range(MAX_DOCUMENTS - 1):
        await start_upload(acme, member, collection)
    tenant, user = await tenant_of(app_engine, acme), UUID(await member.id())
    async with tenant_session(create_session_factory(app_engine), tenant_id=tenant) as other:
        await organizations.lock(other, tenant)
        waiting = asyncio.create_task(start_upload(acme, member, collection, expect=429))
        await asyncio.sleep(0.5)
        assert not waiting.done()
        document, version = uuid4(), uuid4()
        await documents.create_with_version(
            other,
            Document(
                id=document,
                tenant_id=tenant,
                collection_id=UUID(collection),
                title="last",
                uploaded_by=user,
            ),
            DocumentVersion(
                id=version,
                tenant_id=tenant,
                document_id=document,
                version_number=1,
                original_filename="last.pdf",
                mime_type="application/pdf",
                size_bytes=1,
                storage_key=str(version),
                uploaded_by=user,
            ),
        )
    assert (await waiting)["error"]["code"] == "quota_exceeded"


async def test_completing_twice_at_once_makes_one_job(acme: Org, app_engine: AsyncEngine) -> None:
    upload = await start_upload(acme, acme["member"], await create_collection(acme))
    assert await put_file(upload, PDF) == 200
    jobs = await asyncio.gather(*(complete(acme, acme["member"], upload) for _ in range(4)))
    assert len({job["id"] for job in jobs}) == 1
    tenant = await tenant_of(app_engine, acme)
    async with tenant_session(create_session_factory(app_engine), tenant_id=tenant) as session:
        assert await session.scalar(text("SELECT count(*) FROM ingestion_jobs")) == 1


async def test_an_old_upload_expires_and_frees_its_place(
    acme: Org, app_engine: AsyncEngine
) -> None:
    collection, member = await create_collection(acme), acme["member"]
    uploads = [await start_upload(acme, member, collection) for _ in range(MAX_DOCUMENTS)]
    await start_upload(acme, member, collection, expect=429)
    await make_older(app_engine, acme, uploads[0]["version_id"], "2 hours")
    expired = await complete(acme, member, uploads[0], expect=409)
    assert expired["error"]["code"] == "upload_expired"
    await start_upload(acme, member, collection)


async def test_cleanup_removes_only_abandoned_uploads(
    acme: Org,
    globex: Org,
    app_engine: AsyncEngine,
    worker_engine: AsyncEngine,
    storage: S3Storage,
) -> None:
    kept = []
    for org in (acme, globex):
        collection = await create_collection(org)
        kept.append((org, await upload_document(org, org["member"], collection)))
        await make_older(app_engine, org, kept[-1][1]["version_id"], "30 days")
        recent = await start_upload(org, org["member"], collection)
        await make_older(app_engine, org, recent["version_id"], "23 hours")
        abandoned = await start_upload(org, org["member"], collection)
        assert await put_file(abandoned, PDF) == 200
        tenant = await make_older(app_engine, org, abandoned["version_id"], "25 hours")
    sessions = create_session_factory(worker_engine)
    assert await remove_abandoned_uploads(sessions, storage) == 2
    assert await remove_abandoned_uploads(sessions, storage) == 0
    key = original_key(tenant, UUID(abandoned["document_id"]), UUID(abandoned["version_id"]))
    with pytest.raises(ObjectMissingError):
        await storage.head(upload_key(key))
    for org, upload in kept:
        await org["member"].call(
            "GET", f"{org.path}/documents/{upload['document_id']}/download-url", expect=200
        )
        async with tenant_session(
            create_session_factory(app_engine), tenant_id=await tenant_of(app_engine, org)
        ) as session:
            assert await session.scalar(text("SELECT count(*) FROM documents")) == 2


async def test_storage_down_is_a_clear_error_and_can_be_retried(
    acme: Org, api: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload = await start_upload(acme, acme["member"], await create_collection(acme))
    assert await put_file(upload, PDF) == 200

    async def down(*_: object, **__: object) -> None:
        raise StorageError("down")

    with monkeypatch.context() as patch:
        patch.setattr(S3Storage, "head", down)
        failed = await complete(acme, acme["member"], upload, expect=503)
        assert failed["error"]["code"] == "storage_unavailable"
    await complete(acme, acme["member"], upload)


async def test_collections_change_and_only_empty_ones_are_deleted(acme: Org) -> None:
    member = acme["member"]
    collection = await create_collection(acme, name="Plans", description="Old")
    path = f"{acme.path}/collections/{collection}"
    changed = await member.call(
        "PATCH", path, json={"name": "New plans", "description": ""}, expect=200
    )
    assert (changed.json()["name"], changed.json()["description"]) == ("New plans", None)
    await upload_document(acme, member, collection)
    listed = await member.call("GET", f"{acme.path}/collections", expect=200)
    assert listed.json()["items"][0]["document_count"] == 1
    refused = await member.call("DELETE", path, expect=409)
    assert refused.json()["error"]["code"] == "collection_not_empty"
    empty = await create_collection(acme)
    await member.call("DELETE", f"{acme.path}/collections/{empty}", expect=204)


async def test_making_a_collection_private_keeps_its_managers(acme: Org) -> None:
    collection = await create_collection(acme)
    path = f"{acme.path}/collections/{collection}"
    await acme["admin"].call("PATCH", path, json={"visibility": "private"}, expect=200)
    members = await acme["member"].call("GET", f"{path}/members", expect=200)
    assert {(m["email"], m["access_level"]) for m in members.json()} == {
        ("admin@acme.test", "manage"),
        ("member@acme.test", "manage"),
    }
    await acme["owner"].call("GET", path, expect=404)


async def test_document_list_filters_and_pages(acme: Org) -> None:
    member = acme["member"]
    first, second = await create_collection(acme), await create_collection(acme)
    for name in ("alpha.pdf", "beta 100%.pdf"):
        await upload_document(acme, member, first, filename=name)
    await upload_document(acme, member, second, filename="alpha two.pdf")

    async def titles(query: str) -> list[str]:
        found = await member.call("GET", f"{acme.path}/documents{query}", expect=200)
        return [item["title"] for item in found.json()["items"]]

    assert await titles("") == ["alpha two", "beta 100%", "alpha"]
    assert await titles("?q=ALPHA") == ["alpha two", "alpha"]
    assert await titles("?q=%25") == ["beta 100%"]  # a typed % is not a wildcard
    assert await titles(f"?collection_id={first}&status=queued") == ["beta 100%", "alpha"]
    assert await titles("?status=ready") == []
    page = (await member.call("GET", f"{acme.path}/documents?limit=2")).json()
    assert await titles(f"?limit=2&cursor={page['next_cursor']}") == ["alpha"]
    assert await titles(f"?collection_id={uuid4()}") == []


async def test_excel_file_is_accepted(acme: Org) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as file:
        for name in ("[Content_Types].xml", "xl/workbook.xml"):
            file.writestr(name, "<x/>")
    member = acme["member"]
    upload = await upload_document(
        acme,
        member,
        await create_collection(acme),
        filename="Budget 2026.xlsx",
        content=buffer.getvalue(),
    )
    found = await member.call("GET", f"{acme.path}/documents/{upload['document_id']}", expect=200)
    latest = found.json()["latest_version"]
    assert (latest["status"], latest["original_filename"]) == ("queued", "Budget 2026.xlsx")
