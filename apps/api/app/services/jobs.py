from uuid import UUID

from knowledgeos_db.models import IngestionJob
from sqlalchemy.exc import IntegrityError

from app.core.access import Access
from app.core.config import ApiSettings
from app.core.dependencies import Workspace
from app.core.errors import ApiError
from app.repositories import audit, documents
from app.schemas.documents import JobOut
from app.services.collections import require_access
from app.services.limits import Action, spend


async def _find(workspace: Workspace, job_id: UUID, minimum: Access) -> IngestionJob:
    """A job is as visible as its document. No access looks the same as no job."""
    not_found = ApiError(404, "job_not_found", "Job not found")
    job = await documents.get_job(workspace.session, workspace.tenant_id, job_id)
    if job is None:
        raise not_found
    document = await documents.get_readable(
        workspace.session, workspace.tenant_id, workspace.user.id, job.document_id
    )
    if document is None:
        raise not_found
    await require_access(workspace, document.collection_id, minimum)
    return job


async def get(workspace: Workspace, job_id: UUID) -> JobOut:
    return JobOut.model_validate(await _find(workspace, job_id, Access.read), from_attributes=True)


async def retry(workspace: Workspace, settings: ApiSettings, job_id: UUID) -> JobOut:
    job = await _find(workspace, job_id, Access.write)
    running = ApiError(409, "job_already_running", "This document is already being processed")
    if job.version_id is None or job.status == "succeeded":
        raise ApiError(409, "job_not_failed", "Only a failed job can be tried again")
    latest = await documents.latest_job(workspace.session, workspace.tenant_id, job.version_id)
    if job.status != "dead" or latest is None or latest.id != job.id:
        raise running
    await spend(workspace.session, workspace.user.id, settings, Action.retry)
    try:
        again = await documents.queue_again(workspace.session, workspace.tenant_id, job)
    except IntegrityError as exc:
        raise running from exc
    await audit.record(
        workspace.session,
        tenant_id=workspace.tenant_id,
        actor_id=workspace.user.id,
        action="document.retried",
        target_type="document",
        target_id=job.document_id,
    )
    return JobOut.model_validate(again, from_attributes=True)
