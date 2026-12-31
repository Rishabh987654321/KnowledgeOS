from uuid import UUID

from fastapi import APIRouter

from app.core.dependencies import AdminWorkspace, Membership, Settings
from app.core.pagination import Page, Paging
from app.schemas.conversations import QuestionsLeft, Suggestion
from app.schemas.reports import AuditArea, AuditLogOut, DashboardOut, UsageOut
from app.services import asking, reports

router = APIRouter(prefix="/orgs/{slug}", tags=["reports"])


@router.get("/dashboard")
async def get_dashboard(workspace: Membership) -> DashboardOut:
    return await reports.dashboard(workspace)


@router.get("/questions-left")
async def get_questions_left(workspace: Membership, settings: Settings) -> QuestionsLeft:
    return await asking.questions_left(workspace, settings)


@router.get("/suggested-questions")
async def list_suggested_questions(
    workspace: Membership, collection_id: UUID | None = None
) -> list[Suggestion]:
    return await asking.suggestions(workspace, collection_id)


@router.get("/usage")
async def get_usage(workspace: AdminWorkspace, settings: Settings) -> UsageOut:
    return await reports.usage(workspace, settings)


@router.get("/audit-logs")
async def list_audit_logs(
    workspace: AdminWorkspace, page: Paging, area: AuditArea | None = None
) -> Page[AuditLogOut]:
    return await reports.audit_logs(workspace, page, area)
