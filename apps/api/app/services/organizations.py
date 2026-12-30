from uuid import uuid4

from knowledgeos_db import tenant_session
from knowledgeos_db.session import SessionFactory
from sqlalchemy.exc import IntegrityError

from app.core.config import ApiSettings
from app.core.dependencies import CurrentUser, Workspace
from app.core.errors import ApiError
from app.core.pagination import Page, PageRequest, to_page
from app.core.roles import Role
from app.repositories import audit, organizations
from app.schemas.identity import (
    MeOut,
    OrganizationCreate,
    OrganizationOut,
    SlugAvailability,
    WorkspaceOut,
)
from app.services.limits import Action, spend

RESERVED_SLUGS = frozenset(
    (
        *("app", "api", "www", "admin", "auth", "login", "signup", "org"),
        *("mail", "static", "assets", "support", "status", "docs"),
    )
)


async def me(sessions: SessionFactory, user: CurrentUser) -> MeOut:
    async with tenant_session(sessions, user_id=user.id) as session:
        rows = await organizations.list_for_user(session, user.id)
    return MeOut(
        id=user.id,
        email=user.email,
        memberships=[WorkspaceOut(name=r.name, slug=r.slug, role=Role(r.role)) for r in rows],
    )


async def list_mine(
    sessions: SessionFactory, user: CurrentUser, page: PageRequest
) -> Page[OrganizationOut]:
    async with tenant_session(sessions, user_id=user.id) as session:
        rows = await organizations.list_for_user(session, user.id, page)
    return to_page(list(rows), page, item=OrganizationOut, key=("created_at", "id"))


async def check_slug(sessions: SessionFactory, user: CurrentUser, slug: str) -> SlugAvailability:
    if slug in RESERVED_SLUGS:
        return SlugAvailability(slug=slug, status="reserved")
    async with tenant_session(sessions, user_id=user.id) as session:
        taken = await organizations.slug_exists(session, slug)
    return SlugAvailability(slug=slug, status="taken" if taken else "free")


async def create(
    sessions: SessionFactory, user: CurrentUser, settings: ApiSettings, body: OrganizationCreate
) -> WorkspaceOut:
    taken = ApiError(409, "slug_taken", "That address is already in use")
    if body.slug in RESERVED_SLUGS:
        raise taken
    tenant_id = uuid4()
    try:
        async with tenant_session(sessions, user_id=user.id, tenant_id=tenant_id) as session:
            await spend(session, user.id, settings, Action.organization)
            await organizations.create(session, tenant_id, body.name, body.slug)
            await organizations.add_member(session, tenant_id, user.id, Role.owner)
            await audit.record(
                session,
                tenant_id=tenant_id,
                actor_id=user.id,
                action="organization.created",
                target_type="organization",
                target_id=tenant_id,
            )
    except IntegrityError as exc:
        if "organizations_slug_key" in str(exc.orig):
            raise taken from exc
        raise
    return WorkspaceOut(name=body.name, slug=body.slug, role=Role.owner)


async def rename(workspace: Workspace, name: str) -> WorkspaceOut:
    await organizations.rename(workspace.session, workspace.tenant_id, name)
    await audit.record(
        workspace.session,
        tenant_id=workspace.tenant_id,
        actor_id=workspace.user.id,
        action="organization.renamed",
        target_type="organization",
        target_id=workspace.tenant_id,
    )
    return WorkspaceOut(name=name, slug=workspace.slug, role=workspace.role)
