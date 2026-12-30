"""Uploads go straight from the browser to storage. The API hands out a signed link, then checks
what actually arrived before accepting it. No transaction is open during a storage call."""

import asyncio
import hashlib
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from knowledgeos_common.storage import (
    ObjectChangedError,
    ObjectMissingError,
    Storage,
    StorageError,
    original_key,
    upload_key,
)
from knowledgeos_common.titles import title_from_filename
from knowledgeos_db.models import Document, DocumentVersion
from knowledgeos_db.session import SessionFactory

from app.core.access import Access
from app.core.config import ApiSettings
from app.core.dependencies import CurrentUser, Workspace, open_workspace
from app.core.errors import ApiError
from app.core.filetypes import content_matches, type_from_name
from app.repositories import audit, documents, organizations
from app.schemas.documents import JobOut, ReplacementStart, UploadStart, UploadStarted
from app.services import lifecycle
from app.services.collections import require_access
from app.services.documents import not_found, storage_unavailable
from app.services.limits import Action, spend

UPLOAD_LINK_SECONDS = 600


def _unsupported() -> ApiError:
    return ApiError(
        415,
        "unsupported_file_type",
        "Upload a PDF, Word (.docx), Excel (.xlsx), TXT or Markdown file",
    )


async def start(
    slug: str,
    sessions: SessionFactory,
    user: CurrentUser,
    storage: Storage,
    settings: ApiSettings,
    body: UploadStart,
) -> UploadStarted:
    document_id, version_id = uuid4(), uuid4()
    async with open_workspace(slug, sessions, user) as workspace:
        await require_access(workspace, body.collection_id, Access.write)
        mime_type = _check_file(settings, body)
        await spend(workspace.session, user.id, settings, Action.upload)
        # One at a time per organization, so uploads started together can't pass the limit.
        await organizations.lock(workspace.session, workspace.tenant_id)
        count = await documents.count_live(workspace.session, workspace.tenant_id)
        if count >= settings.max_documents_per_tenant:
            raise ApiError(
                429,
                "quota_exceeded",
                f"This organization has reached its limit of {settings.max_documents_per_tenant}"
                " documents",
            )
        version = _version(workspace, document_id, version_id, body, mime_type)
        await documents.create_with_version(
            workspace.session,
            Document(
                id=document_id,
                tenant_id=workspace.tenant_id,
                collection_id=body.collection_id,
                title=title_from_filename(body.filename),
                uploaded_by=user.id,
            ),
            version,
        )
        key = version.storage_key
    return await _link(storage, document_id, version_id, key, body.size_bytes, mime_type)


async def replace(
    slug: str,
    sessions: SessionFactory,
    user: CurrentUser,
    storage: Storage,
    settings: ApiSettings,
    document_id: UUID,
    body: ReplacementStart,
) -> UploadStarted:
    """A new version. The active one stays in use until this one is ready."""
    version_id = uuid4()
    async with open_workspace(slug, sessions, user) as workspace:
        await lifecycle.lock(workspace, document_id, Access.write)
        mime_type = _check_file(settings, body)
        await spend(workspace.session, user.id, settings, Action.upload)
        version = _version(workspace, document_id, version_id, body, mime_type)
        await documents.add_version(workspace.session, version)
        key = version.storage_key
    return await _link(storage, document_id, version_id, key, body.size_bytes, mime_type)


def _check_file(settings: ApiSettings, body: ReplacementStart) -> str:
    """Its type. What really arrives is checked again after the upload."""
    mime_type = type_from_name(body.filename)
    if mime_type is None:
        raise _unsupported()
    if body.size_bytes > settings.max_upload_size_mb * 1024 * 1024:
        raise ApiError(
            413, "file_too_large", f"Files can be up to {settings.max_upload_size_mb} MB"
        )
    return mime_type


def _version(
    workspace: Workspace,
    document_id: UUID,
    version_id: UUID,
    body: ReplacementStart,
    mime_type: str,
) -> DocumentVersion:
    return DocumentVersion(
        id=version_id,
        tenant_id=workspace.tenant_id,
        document_id=document_id,
        version_number=1,
        original_filename=body.filename,
        mime_type=mime_type,
        size_bytes=body.size_bytes,
        storage_key=original_key(workspace.tenant_id, document_id, version_id),
        uploaded_by=workspace.user.id,
    )


async def _link(
    storage: Storage, document_id: UUID, version_id: UUID, key: str, size: int, mime_type: str
) -> UploadStarted:
    try:
        url = await storage.upload_url(
            upload_key(key), content_type=mime_type, size=size, expires_in=UPLOAD_LINK_SECONDS
        )
    except StorageError as exc:
        raise storage_unavailable() from exc
    return UploadStarted(
        document_id=document_id,
        version_id=version_id,
        upload_url=url,
        headers={"Content-Type": mime_type},
        expires_at=datetime.now(UTC) + timedelta(seconds=UPLOAD_LINK_SECONDS),
    )


async def _load(workspace: Workspace, version_id: UUID, *, for_update: bool = False) -> Any:
    """Only the uploader can finish an upload, and only while they can still write there."""
    row = await documents.get_upload(
        workspace.session, workspace.tenant_id, version_id, for_update=for_update
    )
    if row is None or row.DocumentVersion.uploaded_by != workspace.user.id:
        raise not_found()
    await require_access(workspace, row.collection_id, Access.write)
    if row.DocumentVersion.status == "pending_upload" and not row.usable:
        raise ApiError(409, "upload_expired", "This upload has expired. Start it again")
    return row.DocumentVersion


async def _existing_job(workspace: Workspace, version_id: UUID) -> JobOut:
    job = await documents.latest_job(workspace.session, workspace.tenant_id, version_id)
    if job is None:
        raise not_found()
    return JobOut.model_validate(job, from_attributes=True)


async def complete(
    slug: str,
    sessions: SessionFactory,
    user: CurrentUser,
    storage: Storage,
    settings: ApiSettings,
    version_id: UUID,
) -> JobOut:
    async with open_workspace(slug, sessions, user) as workspace:
        version = await _load(workspace, version_id)
        if version.status != "pending_upload":
            return await _existing_job(workspace, version_id)

    uploaded = upload_key(version.storage_key)
    problem: ApiError | None = None
    content_hash = ""
    try:
        found = await storage.head(uploaded)
        limit = settings.max_upload_size_mb * 1024 * 1024
        if found.size > limit or found.size != version.size_bytes:
            problem = ApiError(
                413, "file_too_large", "The file isn't the size that was announced. Try again"
            )
        else:
            content = await storage.read(uploaded, etag=found.etag)
            if await asyncio.to_thread(content_matches, version.mime_type, content):
                content_hash = hashlib.sha256(content).hexdigest()
                # Copies exactly the bytes just checked, to a key no upload link can reach.
                await storage.copy(uploaded, version.storage_key, etag=found.etag)
            else:
                problem = ApiError(
                    415,
                    "unsupported_file_type",
                    "The file's contents don't match its type. It may be damaged or renamed",
                )
        if problem:
            await storage.delete(uploaded)
    except ObjectMissingError as exc:
        # Either nothing arrived, or a second "complete" already finished and tidied up.
        async with open_workspace(slug, sessions, user) as workspace:
            if (await _load(workspace, version_id)).status != "pending_upload":
                return await _existing_job(workspace, version_id)
        raise ApiError(409, "upload_missing", "The file hasn't arrived. Upload it again") from exc
    except ObjectChangedError as exc:
        raise ApiError(409, "upload_changed", "The file changed while it was checked") from exc
    except StorageError as exc:
        raise storage_unavailable() from exc

    if problem:
        # Forget it straight away, so a rejected file doesn't use up the document limit.
        async with open_workspace(slug, sessions, user) as workspace:
            await documents.discard_unfinished(
                workspace.session, workspace.tenant_id, version_id, version.document_id
            )
        raise problem

    async with open_workspace(slug, sessions, user) as workspace:
        # The document first, in the same order as a delete, so that neither can block the other.
        if not await documents.lock(workspace.session, workspace.tenant_id, version.document_id):
            raise not_found()
        version = await _load(workspace, version_id, for_update=True)
        if version.status != "pending_upload":
            return await _existing_job(workspace, version_id)
        job = await documents.queue_version(
            workspace.session, workspace.tenant_id, version, content_hash
        )
        await audit.record(
            workspace.session,
            tenant_id=workspace.tenant_id,
            actor_id=user.id,
            action="document.uploaded" if version.version_number == 1 else "document.replaced",
            target_type="document",
            target_id=version.document_id,
        )
        result = JobOut.model_validate(job, from_attributes=True)
    # A leftover copy is harmless: the upload is accepted. The worker removes such files later.
    with suppress(StorageError):
        await storage.delete(uploaded)
    return result
