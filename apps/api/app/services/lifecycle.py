"""What happens to a document after it was uploaded: another version, processing it again, and
deleting it. The document row is locked first, so two people can't do these at the same moment."""

from typing import Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.core.access import Access
from app.core.config import ApiSettings
from app.core.dependencies import Workspace
from app.core.errors import ApiError
from app.repositories import audit, documents
from app.schemas.documents import DocumentOut, JobOut
from app.services import documents as reading
from app.services.collections import require_access
from app.services.limits import Action, spend


async def lock(workspace: Workspace, document_id: UUID, minimum: Access) -> Any:
    """The document, for someone who may do this. No access looks the same as no document."""
    if not await documents.lock(workspace.session, workspace.tenant_id, document_id):
        raise reading.not_found()
    row = await documents.get_readable(
        workspace.session, workspace.tenant_id, workspace.user.id, document_id
    )
    if row is None:
        raise reading.not_found()
    await require_access(workspace, row.collection_id, minimum)
    return row


async def _audit(
    workspace: Workspace, action: str, document_id: UUID, details: dict[str, str] | None = None
) -> None:
    await audit.record(
        workspace.session,
        tenant_id=workspace.tenant_id,
        actor_id=workspace.user.id,
        action=action,
        target_type="document",
        target_id=document_id,
        details=details,
    )


async def activate(workspace: Workspace, document_id: UUID, version_id: UUID) -> DocumentOut:
    document = await lock(workspace, document_id, Access.write)
    rows = await documents.list_versions(workspace.session, workspace.tenant_id, document_id)
    version = next((row for row in rows if row.id == version_id), None)
    if version is None:
        raise ApiError(404, "version_not_found", "Version not found")
    if version.status != "ready":
        raise ApiError(409, "version_not_ready", "Only a version that is ready can be used")
    if version.id != document.current_version_id:
        await documents.set_active(workspace.session, workspace.tenant_id, version)
        details = {"version": str(version.version_number)}
        await _audit(workspace, "document.version_activated", document_id, details)
    return await reading.get(workspace, document_id)


async def reindex(workspace: Workspace, settings: ApiSettings, document_id: UUID) -> JobOut:
    """Processes the active version again. It keeps answering questions meanwhile."""
    document = await lock(workspace, document_id, Access.write)
    if document.current_version_id is None:
        raise ApiError(409, "version_not_ready", "This document isn't ready yet")
    await spend(workspace.session, workspace.user.id, settings, Action.retry)
    try:
        job = await documents.queue_job(
            workspace.session,
            workspace.tenant_id,
            document_id,
            document.current_version_id,
            kind="reindex",
        )
    except IntegrityError as exc:
        raise ApiError(
            409, "job_already_running", "This document is already being processed"
        ) from exc
    await _audit(workspace, "document.reindexed", document_id)
    return JobOut.model_validate(job, from_attributes=True)


async def delete(workspace: Workspace, document_id: UUID) -> JobOut:
    """Hidden everywhere from this moment. The worker then removes what is stored."""
    document = await lock(workspace, document_id, Access.write)
    if not reading.may_delete(workspace, document):
        raise ApiError(
            403, "insufficient_access", "You can delete documents you uploaded, or manage"
        )
    await documents.hide(workspace.session, workspace.tenant_id, document_id)
    job = await documents.queue_job(
        workspace.session, workspace.tenant_id, document_id, None, kind="delete"
    )
    await _audit(workspace, "document.deleted", document_id)
    return JobOut.model_validate(job, from_attributes=True)
