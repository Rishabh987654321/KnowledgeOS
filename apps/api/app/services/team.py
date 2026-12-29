"""Changes to a team. Each one locks the organization and rechecks the actor's role first,
because that role may have changed while this request waited."""

from uuid import UUID

from app.core.dependencies import Workspace, ensure_role
from app.core.errors import ApiError
from app.core.pagination import Page, PageRequest, to_page
from app.core.roles import Role
from app.repositories import audit, organizations
from app.schemas.identity import MemberOut


async def lock_team(workspace: Workspace, minimum: Role) -> Role:
    await organizations.lock(workspace.session, workspace.tenant_id)
    actor = await organizations.get_member(
        workspace.session, workspace.tenant_id, workspace.user.id
    )
    if actor is None or actor.status != "active":
        raise ApiError(404, "workspace_not_found", "Workspace not found")
    role = Role(actor.role)
    ensure_role(role, minimum)
    return role


async def list_members(workspace: Workspace, page: PageRequest) -> Page[MemberOut]:
    rows = await organizations.list_members(workspace.session, workspace.tenant_id, page)
    return to_page(list(rows), page, item=MemberOut, key=("joined_at", "user_id"))


async def _target_role(workspace: Workspace, user_id: UUID, actor_role: Role) -> Role:
    target = await organizations.get_member(workspace.session, workspace.tenant_id, user_id)
    if target is None:
        raise ApiError(404, "member_not_found", "Member not found")
    role = Role(target.role)
    if role is Role.owner:
        ensure_role(actor_role, Role.owner)
        owners = await organizations.count_active_owners(workspace.session, workspace.tenant_id)
        if owners <= 1:
            raise ApiError(
                409, "last_owner", "An organization needs an owner. Transfer ownership first"
            )
    return role


async def change_role(workspace: Workspace, user_id: UUID, role: Role) -> None:
    actor_role = await lock_team(workspace, Role.admin)
    previous = await _target_role(workspace, user_id, actor_role)
    if previous is role:
        return
    await organizations.set_role(workspace.session, workspace.tenant_id, user_id, role)
    await audit.record(
        workspace.session,
        tenant_id=workspace.tenant_id,
        actor_id=workspace.user.id,
        action="member.role_changed",
        target_type="user",
        target_id=user_id,
        details={"from": previous, "to": role},
    )


async def remove(workspace: Workspace, user_id: UUID) -> None:
    actor_role = await lock_team(workspace, Role.admin)
    previous = await _target_role(workspace, user_id, actor_role)
    await organizations.remove_member(workspace.session, workspace.tenant_id, user_id)
    await audit.record(
        workspace.session,
        tenant_id=workspace.tenant_id,
        actor_id=workspace.user.id,
        action="member.removed",
        target_type="user",
        target_id=user_id,
        details={"role": previous},
    )


async def transfer_ownership(workspace: Workspace, user_id: UUID) -> None:
    """The new owner takes over and the previous owner becomes an admin."""
    await lock_team(workspace, Role.owner)
    target = await organizations.get_member(workspace.session, workspace.tenant_id, user_id)
    if target is None or target.status != "active":
        raise ApiError(404, "member_not_found", "Member not found")
    if user_id == workspace.user.id:
        raise ApiError(409, "already_owner", "You already own this organization")
    session, tenant_id = workspace.session, workspace.tenant_id
    await organizations.set_role(session, tenant_id, user_id, Role.owner)
    await organizations.set_role(session, tenant_id, workspace.user.id, Role.admin)
    await audit.record(
        session,
        tenant_id=tenant_id,
        actor_id=workspace.user.id,
        action="ownership.transferred",
        target_type="user",
        target_id=user_id,
    )
