from uuid import UUID

from fastapi import APIRouter

from app.core.dependencies import Membership, Settings
from app.schemas.documents import JobOut
from app.services import jobs

router = APIRouter(prefix="/orgs/{slug}/jobs", tags=["jobs"])


@router.get("/{job_id}")
async def get_job(workspace: Membership, job_id: UUID) -> JobOut:
    return await jobs.get(workspace, job_id)


@router.post("/{job_id}/retry", status_code=202)
async def retry_job(workspace: Membership, settings: Settings, job_id: UUID) -> JobOut:
    return await jobs.retry(workspace, settings, job_id)
