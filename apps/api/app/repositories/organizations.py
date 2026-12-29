"""Every query names its tenant or user as well as relying on RLS.

That is needed, not only tidy: a user may see their own memberships in other organizations even
while a tenant is set (policy own_memberships).
"""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from knowledgeos_db.models import Organization, OrganizationMember, User
from sqlalchemy import Row, delete, func, select, text, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageRequest
from app.core.roles import Role

type AnyRow = Row[*tuple[Any, ...]]


async def enter_tenant(session: AsyncSession, tenant_id: UUID) -> None:
    await session.execute(
        text("SELECT set_config('app.tenant_id', :tenant_id, true)"), {"tenant_id": str(tenant_id)}
    )


async def find_active_membership(session: AsyncSession, slug: str, user_id: UUID) -> AnyRow | None:
    return (
        await session.execute(
            select(Organization.id, Organization.name, Organization.slug, OrganizationMember.role)
            .join(OrganizationMember, OrganizationMember.tenant_id == Organization.id)
            .where(
                Organization.slug == slug,
                Organization.status == "active",
                OrganizationMember.user_id == user_id,
                OrganizationMember.status == "active",
            )
        )
    ).one_or_none()


async def list_for_user(
    session: AsyncSession, user_id: UUID, page: PageRequest | None = None
) -> Sequence[AnyRow]:
    query = (
        select(
            Organization.id,
            Organization.name,
            Organization.slug,
            Organization.created_at,
            OrganizationMember.role,
        )
        .join(OrganizationMember, OrganizationMember.tenant_id == Organization.id)
        .where(
            OrganizationMember.user_id == user_id,
            OrganizationMember.status == "active",
            Organization.status == "active",
        )
        .order_by(Organization.created_at, Organization.id)
    )
    if page:
        query = query.limit(page.limit + 1)
        if page.after:
            query = query.where(tuple_(Organization.created_at, Organization.id) > page.after)
    return (await session.execute(query)).all()


async def slug_exists(session: AsyncSession, slug: str) -> bool:
    """RLS hides other organizations, so name the one slug that policy slug_lookup may show."""
    await session.execute(text("SELECT set_config('app.slug_lookup', :slug, true)"), {"slug": slug})
    found = await session.scalar(select(func.count()).where(Organization.slug == slug))
    return bool(found)


async def create(session: AsyncSession, tenant_id: UUID, name: str, slug: str) -> None:
    session.add(Organization(id=tenant_id, name=name, slug=slug))
    await session.flush()


async def rename(session: AsyncSession, tenant_id: UUID, name: str) -> None:
    await session.execute(
        update(Organization).where(Organization.id == tenant_id).values(name=name)
    )


async def lock(session: AsyncSession, tenant_id: UUID) -> None:
    """Makes changes to one team happen one at a time, so checks like "last owner" hold."""
    await session.execute(
        select(Organization.id).where(Organization.id == tenant_id).with_for_update(key_share=True)
    )


async def add_member(session: AsyncSession, tenant_id: UUID, user_id: UUID, role: Role) -> None:
    session.add(OrganizationMember(tenant_id=tenant_id, user_id=user_id, role=role))
    await session.flush()


async def get_member(session: AsyncSession, tenant_id: UUID, user_id: UUID) -> AnyRow | None:
    return (
        await session.execute(
            select(OrganizationMember.role, OrganizationMember.status).where(
                OrganizationMember.tenant_id == tenant_id, OrganizationMember.user_id == user_id
            )
        )
    ).one_or_none()


async def has_member_with_email(session: AsyncSession, tenant_id: UUID, email: str) -> bool:
    found = await session.scalar(
        select(func.count())
        .select_from(OrganizationMember)
        .join(User, User.id == OrganizationMember.user_id)
        .where(OrganizationMember.tenant_id == tenant_id, User.email == email)
    )
    return bool(found)


async def list_members(
    session: AsyncSession, tenant_id: UUID, page: PageRequest
) -> Sequence[AnyRow]:
    query = (
        select(
            User.id.label("user_id"),
            User.email,
            User.display_name,
            OrganizationMember.role,
            OrganizationMember.status,
            OrganizationMember.created_at.label("joined_at"),
        )
        .join(User, User.id == OrganizationMember.user_id)
        .where(OrganizationMember.tenant_id == tenant_id)
        .order_by(OrganizationMember.created_at, OrganizationMember.user_id)
        .limit(page.limit + 1)
    )
    if page.after:
        query = query.where(
            tuple_(OrganizationMember.created_at, OrganizationMember.user_id) > page.after
        )
    return (await session.execute(query)).all()


async def count_active_owners(session: AsyncSession, tenant_id: UUID) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(OrganizationMember)
        .where(
            OrganizationMember.tenant_id == tenant_id,
            OrganizationMember.role == Role.owner,
            OrganizationMember.status == "active",
        )
    )
    return count or 0


async def set_role(session: AsyncSession, tenant_id: UUID, user_id: UUID, role: Role) -> None:
    await session.execute(
        update(OrganizationMember)
        .where(OrganizationMember.tenant_id == tenant_id, OrganizationMember.user_id == user_id)
        .values(role=role)
    )


async def remove_member(session: AsyncSession, tenant_id: UUID, user_id: UUID) -> None:
    await session.execute(
        delete(OrganizationMember).where(
            OrganizationMember.tenant_id == tenant_id, OrganizationMember.user_id == user_id
        )
    )
