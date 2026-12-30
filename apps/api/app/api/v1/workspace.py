from uuid import UUID

from fastapi import APIRouter

from app.core.dependencies import AdminWorkspace, Membership, OwnerWorkspace, Settings
from app.core.pagination import Page, Paging
from app.schemas.identity import (
    InvitationCreate,
    InvitationCreated,
    InvitationOut,
    MemberOut,
    MemberUpdate,
    OrganizationUpdate,
    OwnershipTransfer,
    WorkspaceOut,
)
from app.services import invitations, organizations, team

router = APIRouter(prefix="/orgs/{slug}", tags=["workspace"])


@router.get("")
async def get_workspace(workspace: Membership) -> WorkspaceOut:
    return WorkspaceOut(name=workspace.name, slug=workspace.slug, role=workspace.role)


@router.patch("")
async def update_workspace(workspace: AdminWorkspace, body: OrganizationUpdate) -> WorkspaceOut:
    return await organizations.rename(workspace, body.name)


@router.get("/members")
async def list_members(workspace: Membership, page: Paging) -> Page[MemberOut]:
    return await team.list_members(workspace, page)


@router.patch("/members/{user_id}", status_code=204)
async def change_member_role(workspace: AdminWorkspace, user_id: UUID, body: MemberUpdate) -> None:
    await team.change_role(workspace, user_id, body.role)


@router.delete("/members/{user_id}", status_code=204)
async def remove_member(workspace: AdminWorkspace, user_id: UUID) -> None:
    await team.remove(workspace, user_id)


@router.post("/ownership-transfer", status_code=204)
async def transfer_ownership(workspace: OwnerWorkspace, body: OwnershipTransfer) -> None:
    await team.transfer_ownership(workspace, body.user_id)


@router.get("/invitations")
async def list_invitations(workspace: AdminWorkspace, page: Paging) -> Page[InvitationOut]:
    return await invitations.list_pending(workspace, page)


@router.post("/invitations", status_code=201)
async def create_invitation(
    workspace: AdminWorkspace, settings: Settings, body: InvitationCreate
) -> InvitationCreated:
    return await invitations.invite(workspace, settings, body)


@router.delete("/invitations/{invitation_id}", status_code=204)
async def revoke_invitation(workspace: AdminWorkspace, invitation_id: UUID) -> None:
    await invitations.revoke(workspace, invitation_id)
