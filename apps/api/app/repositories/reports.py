"""What owners and admins may look up about their organization."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from typing import Any
from uuid import UUID

from knowledgeos_db.models import (
    AuditLog,
    Collection,
    Document,
    DocumentVersion,
    OrganizationMember,
    UsageEvent,
    User,
)
from knowledgeos_db.usage import TODAY
from sqlalchemy import Date, Row, case, cast, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageRequest
from app.repositories.collections import readable

type AnyRow = Row[*tuple[Any, ...]]


async def today(session: AsyncSession) -> date:
    found: date | None = await session.scalar(select(TODAY))
    assert found  # noqa: S101
    return found


async def usage_by_day(session: AsyncSession, tenant_id: UUID, since: date) -> Sequence[AnyRow]:
    day = cast(func.timezone("UTC", UsageEvent.created_at), Date).label("day")
    tokens = UsageEvent.input_tokens + UsageEvent.output_tokens
    return (
        await session.execute(
            select(
                day,
                func.count().filter(UsageEvent.kind == "chat").label("questions"),
                func.sum(case((UsageEvent.kind == "chat", tokens), else_=0)).label("answers"),
                func.sum(case((UsageEvent.kind != "chat", tokens), else_=0)).label("search"),
            )
            .where(
                UsageEvent.tenant_id == tenant_id,
                UsageEvent.created_at >= datetime.combine(since, time(), UTC),
            )
            .group_by(day)
        )
    ).all()


async def stored_bytes(session: AsyncSession, tenant_id: UUID) -> int:
    """Every version that is kept, since each one is a file."""
    total = await session.scalar(
        select(func.coalesce(func.sum(DocumentVersion.size_bytes), 0))
        .join(
            Document,
            (Document.tenant_id == DocumentVersion.tenant_id)
            & (Document.id == DocumentVersion.document_id),
        )
        .where(
            DocumentVersion.tenant_id == tenant_id,
            DocumentVersion.status != "pending_upload",
            Document.deleted_at.is_(None),
        )
    )
    return int(total or 0)


async def audit_logs(
    session: AsyncSession, tenant_id: UUID, page: PageRequest, *, area: str | None
) -> Sequence[AnyRow]:
    """Newest first."""
    query = (
        select(
            AuditLog.id,
            AuditLog.created_at,
            User.email.label("actor_email"),
            AuditLog.action,
            AuditLog.target_type,
            AuditLog.target_id,
            AuditLog.details,
        )
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.tenant_id == tenant_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(page.limit + 1)
    )
    if area:
        query = query.where(AuditLog.action.startswith(f"{area}.", autoescape=True))
    if page.after:
        query = query.where(tuple_(AuditLog.created_at, AuditLog.id) < page.after)
    return (await session.execute(query)).all()


async def names(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, ids: set[UUID]
) -> dict[UUID, str]:
    """Titles only of documents this person may read. Admins may see every collection's name, and
    the address of everyone who is a member."""
    found = (
        select(Collection.id, Collection.name).where(
            Collection.tenant_id == tenant_id, Collection.id.in_(ids)
        ),
        select(Document.id, Document.title)
        .join(
            Collection,
            (Collection.tenant_id == Document.tenant_id)
            & (Collection.id == Document.collection_id),
        )
        .where(
            Document.tenant_id == tenant_id,
            Document.id.in_(ids),
            Document.deleted_at.is_(None),
            readable(user_id),
        ),
        select(User.id, User.email)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .where(OrganizationMember.tenant_id == tenant_id, User.id.in_(ids)),
    )
    result: dict[UUID, str] = {}
    for query in found:
        for row_id, name in await session.execute(query):
            result[row_id] = name
    return result
