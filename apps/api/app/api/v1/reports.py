from fastapi import APIRouter

from app.core.dependencies import AdminWorkspace, Settings
from app.core.pagination import Page, Paging
from app.schemas.reports import AuditArea, AuditLogOut, UsageOut
from app.services import reports

router = APIRouter(prefix="/orgs/{slug}", tags=["reports"])


@router.get("/usage")
async def get_usage(workspace: AdminWorkspace, settings: Settings) -> UsageOut:
    return await reports.usage(workspace, settings)


@router.get("/audit-logs")
async def list_audit_logs(
    workspace: AdminWorkspace, page: Paging, area: AuditArea | None = None
) -> Page[AuditLogOut]:
    return await reports.audit_logs(workspace, page, area)
