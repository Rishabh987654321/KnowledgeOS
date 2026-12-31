"""Deleting your own account."""

from dataclasses import dataclass, field
from uuid import UUID

from knowledgeos_db import tenant_session
from knowledgeos_db.session import SessionFactory
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import CurrentUser
from app.core.errors import ApiError
from app.core.identity_provider import IdentityProvider
from app.core.roles import Role
from app.repositories import accounts, audit, documents, organizations
from app.schemas.identity import AccountDeleted, DeletionPlan, WorkspaceOut


@dataclass
class _Plan:
    """Each organization with its ID."""

    deleted: list[tuple[UUID, WorkspaceOut]] = field(default_factory=list)
    left: list[tuple[UUID, WorkspaceOut]] = field(default_factory=list)
    transfer_first: list[tuple[UUID, WorkspaceOut]] = field(default_factory=list)


async def _plan(session: AsyncSession, user: CurrentUser) -> _Plan:
    """What happens to each organization. They stay locked, so nobody can join or leave one before
    the deletion is saved."""
    plan = _Plan()
    # Always in the same order, so that two people doing this can't wait for each other.
    for row in sorted(await organizations.list_for_user(session, user.id), key=lambda r: r.id):
        await organizations.enter_tenant(session, row.id)
        await organizations.lock(session, row.id)
        member = await organizations.get_member(session, row.id, user.id)
        if member is None:  # removed while this waited
            continue
        role = Role(member.role)
        if not await accounts.count_others(session, row.id, user.id):
            group = plan.deleted
        elif role is Role.owner and await organizations.count_active_owners(session, row.id) <= 1:
            group = plan.transfer_first
        else:
            group = plan.left
        group.append((row.id, WorkspaceOut(name=row.name, slug=row.slug, role=role)))
    return plan


async def preview(sessions: SessionFactory, user: CurrentUser) -> DeletionPlan:
    async with tenant_session(sessions, user_id=user.id) as session:
        plan = await _plan(session, user)
    return DeletionPlan(
        deleted=[found for _, found in plan.deleted],
        left=[found for _, found in plan.left],
        transfer_first=[found for _, found in plan.transfer_first],
    )


async def delete(
    sessions: SessionFactory, provider: IdentityProvider, user: CurrentUser
) -> AccountDeleted:
    """First everything here, all or nothing. Then the login, which another service keeps."""
    async with tenant_session(sessions, user_id=user.id) as session:
        await accounts.delete_conversations(session, user.id)
        await accounts.delete_invitations_to(session, user.email)
        plan = await _plan(session, user)
        if plan.transfer_first:
            names = ", ".join(found.name for _, found in plan.transfer_first)
            raise ApiError(409, "last_owner", f"Make someone else the owner first: {names}")
        for tenant_id, found in plan.left:
            await organizations.enter_tenant(session, tenant_id)
            await audit.record(
                session,
                tenant_id=tenant_id,
                actor_id=user.id,
                action="member.left",
                target_type="user",
                target_id=user.id,
                details={"role": found.role},
            )
            await organizations.remove_member(session, tenant_id, user.id)
        for tenant_id, _ in plan.deleted:
            await organizations.enter_tenant(session, tenant_id)
            for document_id in await accounts.all_documents(session, tenant_id):
                await documents.hide(session, tenant_id, document_id)
                await documents.queue_job(session, tenant_id, document_id, None, kind="delete")
            await organizations.remove_member(session, tenant_id, user.id)
            await accounts.close_organization(session, tenant_id)
        await accounts.forget(session, user.id)
    return AccountDeleted(login_deleted=await provider.delete_login(user.access_token))
