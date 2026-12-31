from datetime import timedelta
from uuid import UUID

from app.core.config import ApiSettings
from app.core.dependencies import Workspace
from app.core.pagination import Page, PageRequest, to_page
from app.repositories import conversations, documents, reports
from app.schemas.reports import (
    AnswersRated,
    AuditLogOut,
    DashboardOut,
    DocumentCounts,
    FirstSteps,
    UsageDay,
    UsageLimit,
    UsageOut,
)

USAGE_DAYS = 30


async def dashboard(workspace: Workspace) -> DashboardOut:
    counts = await documents.count_by_status(
        workspace.session, workspace.tenant_id, workspace.user.id
    )
    session, tenant_id, user_id = workspace.session, workspace.tenant_id, workspace.user.id
    steps = FirstSteps(
        collection=await reports.has_collection(session, tenant_id, user_id),
        document=bool(counts),
        question=await conversations.has_asked(session, tenant_id, user_id),
        teammate=await reports.has_teammate(session, tenant_id, user_id),
    )
    return DashboardOut(documents=DocumentCounts(**counts), first_steps=steps)


async def usage(workspace: Workspace, limits: ApiSettings) -> UsageOut:
    session, tenant_id = workspace.session, workspace.tenant_id
    today = await reports.today(session)
    first = today - timedelta(days=USAGE_DAYS - 1)
    found = {row.day: row for row in await reports.usage_by_day(session, tenant_id, first)}
    days = []
    for number in range(USAGE_DAYS):
        day = first + timedelta(days=number)
        row = found.get(day)
        days.append(
            UsageDay(
                day=day,
                questions=row.questions if row else 0,
                answer_tokens=row.answers if row else 0,
                search_tokens=row.search if row else 0,
            )
        )
    return UsageOut(
        days=days,
        questions_today=UsageLimit(used=days[-1].questions, limit=limits.max_chats_per_tenant_day),
        documents=UsageLimit(
            used=await documents.count_live(session, tenant_id),
            limit=limits.max_documents_per_tenant,
        ),
        questions_per_person=limits.max_chats_per_user_day,
        stored_bytes=await reports.stored_bytes(session, tenant_id),
        answers_rated=AnswersRated(**await reports.ratings(session, tenant_id, first)),
    )


async def audit_logs(
    workspace: Workspace, page: PageRequest, area: str | None
) -> Page[AuditLogOut]:
    rows = await reports.audit_logs(workspace.session, workspace.tenant_id, page, area=area)
    mentioned = {row.target_id for row in rows if row.target_id}
    mentioned |= {UUID(row.details["user_id"]) for row in rows if "user_id" in row.details}
    names = await reports.names(
        workspace.session, workspace.tenant_id, workspace.user.id, mentioned
    )
    items = []
    for row in rows:
        details = {name: str(value) for name, value in row.details.items()}
        if "user_id" in details:
            person = names.get(UUID(details.pop("user_id")))
            details |= {"person": person} if person else {}
        items.append(
            AuditLogOut(
                id=row.id,
                created_at=row.created_at,
                actor_email=row.actor_email,
                action=row.action,
                target_type=row.target_type,
                target_id=row.target_id,
                target_name=names.get(row.target_id),
                details=details,
            )
        )
    return to_page(items, page, item=AuditLogOut, key=("created_at", "id"))
