from typing import Annotated

from fastapi import APIRouter, Path, Request

from app.core.dependencies import Sessions, Settings, User
from app.core.pagination import Page, Paging
from app.schemas.identity import (
    AccountDeleted,
    DeletionPlan,
    InvitationAccept,
    MeOut,
    OrganizationCreate,
    OrganizationOut,
    Slug,
    SlugAvailability,
    WorkspaceOut,
)
from app.services import accounts, invitations, organizations

router = APIRouter(tags=["account"])


@router.get("/auth/me")
async def me(sessions: Sessions, user: User) -> MeOut:
    return await organizations.me(sessions, user)


@router.get("/auth/me/deletion")
async def preview_deletion(sessions: Sessions, user: User) -> DeletionPlan:
    return await accounts.preview(sessions, user)


@router.delete("/auth/me")
async def delete_account(request: Request, sessions: Sessions, user: User) -> AccountDeleted:
    return await accounts.delete(sessions, request.app.state.identity_provider, user)


@router.get("/orgs")
async def list_organizations(sessions: Sessions, user: User, page: Paging) -> Page[OrganizationOut]:
    return await organizations.list_mine(sessions, user, page)


@router.post("/orgs", status_code=201)
async def create_organization(
    sessions: Sessions, user: User, settings: Settings, body: OrganizationCreate
) -> WorkspaceOut:
    return await organizations.create(sessions, user, settings, body)


@router.get("/slugs/{slug}/availability")
async def slug_availability(
    sessions: Sessions, user: User, slug: Annotated[Slug, Path()]
) -> SlugAvailability:
    return await organizations.check_slug(sessions, user, slug)


@router.post("/invitations/accept")
async def accept_invitation(
    request: Request, sessions: Sessions, user: User, body: InvitationAccept
) -> WorkspaceOut:
    return await invitations.accept(sessions, request.app.state.identity_provider, user, body.token)
