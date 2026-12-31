"""Removing one person. The first two run before a tenant is chosen, which is what lets them reach
that person's rows in every organization (policies own_conversations_* and own_invitations_*)."""

from uuid import UUID

from knowledgeos_db.models import (
    Collection,
    Conversation,
    Document,
    Invitation,
    Organization,
    OrganizationMember,
    User,
)
from sqlalchemy import cast, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import Text

DELETED_EMAIL = "Deleted account"


async def delete_conversations(session: AsyncSession, user_id: UUID) -> None:
    await session.execute(delete(Conversation).where(Conversation.user_id == user_id))


async def delete_invitations_to(session: AsyncSession, email: str) -> None:
    await session.execute(delete(Invitation).where(Invitation.email == email))


async def count_others(session: AsyncSession, tenant_id: UUID, user_id: UUID) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(OrganizationMember)
        .where(OrganizationMember.tenant_id == tenant_id, OrganizationMember.user_id != user_id)
    )
    return count or 0


async def all_documents(session: AsyncSession, tenant_id: UUID) -> list[UUID]:
    """Also private ones: the organization they belong to is going away."""
    found = await session.scalars(
        select(Document.id)
        .where(Document.tenant_id == tenant_id, Document.deleted_at.is_(None))
        .order_by(Document.id)
        .with_for_update()
    )
    return list(found)


async def close_organization(session: AsyncSession, tenant_id: UUID) -> None:
    """An empty shell stays, because the worker still has files to delete in it. What people wrote
    is cleared and its web address becomes free."""
    await session.execute(delete(Invitation).where(Invitation.tenant_id == tenant_id))
    await session.execute(
        update(Collection)
        .where(Collection.tenant_id == tenant_id)
        .values(name=cast(Collection.id, Text), description=None)
    )
    await session.execute(
        update(Organization)
        .where(Organization.id == tenant_id)
        .values(name="Deleted organization", slug=f"deleted-{tenant_id.hex[:24]}", status="deleted")
    )


async def forget(session: AsyncSession, user_id: UUID) -> None:
    """The row stays, because documents and the audit log point to it. It names nobody."""
    await session.execute(
        update(User)
        .where(User.id == user_id)
        .values(email=DELETED_EMAIL, display_name=None, deleted_at=func.now())
    )
