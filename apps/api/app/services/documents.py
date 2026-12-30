from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from knowledgeos_common.storage import Storage, StorageError
from knowledgeos_db.session import SessionFactory

from app.core.access import Access
from app.core.dependencies import CurrentUser, Workspace, open_workspace
from app.core.errors import ApiError
from app.core.pagination import Page, PageRequest, encode_cursor
from app.repositories import documents
from app.schemas.documents import DocumentOut, DownloadUrl, LatestVersion, Reindex, VersionOut
from app.services.collections import access_of

# A signed link can't be withdrawn, so it lives only long enough to start the download.
DOWNLOAD_LINK_SECONDS = 60


def may_delete(workspace: Workspace, document: Any) -> bool:
    """Those who manage the collection, and whoever uploaded it while they can still write."""
    access = access_of(workspace, document)
    if access is None:
        return False
    mine: bool = document.uploaded_by == workspace.user.id
    return access is Access.manage or (mine and access.at_least(Access.write))


def not_found() -> ApiError:
    return ApiError(404, "document_not_found", "Document not found")


def storage_unavailable() -> ApiError:
    return ApiError(
        503,
        "storage_unavailable",
        "File storage can't be reached right now",
        headers={"Retry-After": "10"},
    )


def _out(workspace: Workspace, row: Any) -> DocumentOut:
    access = access_of(workspace, row)
    assert access  # noqa: S101 -- only readable documents get here
    reindexing = row.reindex_kind == "reindex" and row.reindex_status != "succeeded"
    return DocumentOut(
        id=row.id,
        title=row.title,
        collection_id=row.collection_id,
        collection_name=row.collection_name,
        created_at=row.created_at,
        current_version_id=row.current_version_id,
        latest_version=LatestVersion(
            id=row.version_id,
            version_number=row.version_number,
            original_filename=row.original_filename,
            mime_type=row.mime_type,
            size_bytes=row.size_bytes,
            page_count=row.page_count,
            status=row.status,
            error_code=row.error_code,
            job_id=row.job_id,
            stage=row.stage if row.status == "processing" else None,
        ),
        reindex=Reindex(job_id=row.reindex_id, failed=row.reindex_status == "dead")
        if reindexing
        else None,
        access=access,
        can_delete=may_delete(workspace, row),
    )


async def list_readable(
    workspace: Workspace,
    page: PageRequest,
    *,
    collection_id: UUID | None,
    status: str | None,
    search: str | None,
) -> Page[DocumentOut]:
    rows = await documents.list_readable(
        workspace.session,
        workspace.tenant_id,
        workspace.user.id,
        page,
        collection_id=collection_id,
        status=status,
        search=search,
    )
    shown = rows[: page.limit]
    more = len(rows) > page.limit
    return Page(
        items=[_out(workspace, row) for row in shown],
        next_cursor=encode_cursor(shown[-1].created_at, shown[-1].id) if more else None,
    )


async def _readable(workspace: Workspace, document_id: UUID) -> Any:
    row = await documents.get_readable(
        workspace.session, workspace.tenant_id, workspace.user.id, document_id
    )
    if row is None:
        raise not_found()
    return row


async def get(workspace: Workspace, document_id: UUID) -> DocumentOut:
    return _out(workspace, await _readable(workspace, document_id))


async def versions(workspace: Workspace, document_id: UUID) -> list[VersionOut]:
    document = await _readable(workspace, document_id)
    rows = await documents.list_versions(workspace.session, workspace.tenant_id, document_id)
    fields = [name for name in VersionOut.model_fields if name != "is_current"]
    return [
        VersionOut(
            **{name: getattr(row, name) for name in fields},
            is_current=row.id == document.current_version_id,
        )
        for row in rows
    ]


async def download_url(
    slug: str,
    sessions: SessionFactory,
    user: CurrentUser,
    storage: Storage,
    document_id: UUID,
    version_id: UUID | None,
) -> DownloadUrl:
    async with open_workspace(slug, sessions, user) as workspace:
        document = await _readable(workspace, document_id)
        wanted = version_id or document.current_version_id or document.version_id
        rows = await documents.list_versions(workspace.session, workspace.tenant_id, document_id)
        version = next((row for row in rows if row.id == wanted), None)
        if version is None or version.status == "pending_upload":
            raise not_found()
    try:
        url = await storage.download_url(
            version.storage_key,
            filename=version.original_filename,
            expires_in=DOWNLOAD_LINK_SECONDS,
        )
    except StorageError as exc:
        raise storage_unavailable() from exc
    return DownloadUrl(
        url=url, expires_at=datetime.now(UTC) + timedelta(seconds=DOWNLOAD_LINK_SECONDS)
    )
