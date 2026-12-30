from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.core.dependencies import Files, Membership, Sessions, Settings, User
from app.core.pagination import Page, Paging
from app.schemas.documents import (
    ActiveVersion,
    DocumentOut,
    DownloadUrl,
    JobOut,
    ReplacementStart,
    UploadStart,
    UploadStarted,
    VersionOut,
    VersionStatus,
)
from app.services import documents, lifecycle, uploads

router = APIRouter(prefix="/orgs/{slug}/documents", tags=["documents"])


@router.get("")
async def list_documents(
    workspace: Membership,
    page: Paging,
    collection_id: UUID | None = None,
    status: VersionStatus | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> Page[DocumentOut]:
    return await documents.list_readable(
        workspace, page, collection_id=collection_id, status=status, search=q
    )


# These two also call storage, so they open their own short transactions.
@router.post("/uploads", status_code=201)
async def start_upload(
    slug: str, sessions: Sessions, user: User, files: Files, settings: Settings, body: UploadStart
) -> UploadStarted:
    return await uploads.start(slug, sessions, user, files, settings, body)


@router.post("/uploads/{version_id}/complete")
async def complete_upload(
    slug: str, version_id: UUID, sessions: Sessions, user: User, files: Files, settings: Settings
) -> JobOut:
    return await uploads.complete(slug, sessions, user, files, settings, version_id)


@router.post("/{document_id}/uploads", status_code=201)
async def start_replacement(
    slug: str,
    document_id: UUID,
    sessions: Sessions,
    user: User,
    files: Files,
    settings: Settings,
    body: ReplacementStart,
) -> UploadStarted:
    """Then complete it like any other upload."""
    return await uploads.replace(slug, sessions, user, files, settings, document_id, body)


@router.put("/{document_id}/active-version")
async def set_active_version(
    workspace: Membership, document_id: UUID, body: ActiveVersion
) -> DocumentOut:
    return await lifecycle.activate(workspace, document_id, body.version_id)


@router.post("/{document_id}/reindex", status_code=202)
async def reindex_document(workspace: Membership, settings: Settings, document_id: UUID) -> JobOut:
    return await lifecycle.reindex(workspace, settings, document_id)


@router.delete("/{document_id}", status_code=202)
async def delete_document(workspace: Membership, document_id: UUID) -> JobOut:
    return await lifecycle.delete(workspace, document_id)


@router.get("/{document_id}")
async def get_document(workspace: Membership, document_id: UUID) -> DocumentOut:
    return await documents.get(workspace, document_id)


@router.get("/{document_id}/versions")
async def list_versions(workspace: Membership, document_id: UUID) -> list[VersionOut]:
    return await documents.versions(workspace, document_id)


@router.get("/{document_id}/download-url")
async def get_download_url(
    slug: str,
    document_id: UUID,
    sessions: Sessions,
    user: User,
    files: Files,
    version_id: UUID | None = None,
) -> DownloadUrl:
    return await documents.download_url(slug, sessions, user, files, document_id, version_id)
