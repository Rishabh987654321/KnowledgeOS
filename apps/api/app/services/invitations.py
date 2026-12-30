import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from knowledgeos_db import tenant_session
from knowledgeos_db.session import SessionFactory

from app.core.config import ApiSettings
from app.core.dependencies import CurrentUser, Workspace
from app.core.errors import ApiError
from app.core.identity_provider import IdentityProvider
from app.core.pagination import Page, PageRequest, to_page
from app.core.roles import Role
from app.repositories import audit, invitations, organizations
from app.schemas.identity import InvitationCreate, InvitationCreated, InvitationOut, WorkspaceOut
from app.services.limits import Action, spend
from app.services.team import lock_team

VALID_FOR = timedelta(days=7)


def hash_token(token: str) -> str:
    # The token is 256 random bits, so a plain hash is enough: there is nothing to guess.
    return hashlib.sha256(token.encode()).hexdigest()


async def list_pending(workspace: Workspace, page: PageRequest) -> Page[InvitationOut]:
    rows = await invitations.list_pending(workspace.session, workspace.tenant_id, page)
    return to_page(list(rows), page, item=InvitationOut, key=("created_at", "id"))


async def invite(
    workspace: Workspace, settings: ApiSettings, body: InvitationCreate
) -> InvitationCreated:
    await lock_team(workspace, Role.admin)
    session, tenant_id = workspace.session, workspace.tenant_id
    if await organizations.has_member_with_email(session, tenant_id, body.email):
        raise ApiError(409, "already_member", "That person is already in this organization")
    await spend(session, workspace.user.id, settings, Action.invitation)
    # Inviting someone again replaces the old link.
    await invitations.delete_pending(session, tenant_id, email=body.email)
    token = secrets.token_urlsafe(32)
    invitation = await invitations.create(
        session,
        tenant_id=tenant_id,
        email=body.email,
        role=body.role,
        token_hash=hash_token(token),
        invited_by=workspace.user.id,
        expires_at=datetime.now(UTC) + VALID_FOR,
    )
    await audit.record(
        session,
        tenant_id=tenant_id,
        actor_id=workspace.user.id,
        action="invitation.created",
        target_type="invitation",
        target_id=invitation.id,
        details={"role": body.role},
    )
    shown = InvitationOut.model_validate(invitation, from_attributes=True)
    return InvitationCreated(**shown.model_dump(), token=token)


async def revoke(workspace: Workspace, invitation_id: UUID) -> None:
    await lock_team(workspace, Role.admin)
    deleted = await invitations.delete_pending(
        workspace.session, workspace.tenant_id, invitation_id=invitation_id
    )
    if not deleted:
        raise ApiError(404, "invitation_not_found", "Invitation not found")
    await audit.record(
        workspace.session,
        tenant_id=workspace.tenant_id,
        actor_id=workspace.user.id,
        action="invitation.revoked",
        target_type="invitation",
        target_id=invitation_id,
    )


async def accept(
    sessions: SessionFactory, identity: IdentityProvider, user: CurrentUser, token: str
) -> WorkspaceOut:
    token_hash = hash_token(token)
    not_found = ApiError(
        404, "invitation_not_found", "This invitation has expired, was used or was withdrawn"
    )
    async with tenant_session(sessions, user_id=user.id) as session:
        invitation = await invitations.find_usable(session, token_hash)
    if invitation is None:
        raise not_found

    # No transaction is open during this network call.
    email = await identity.confirmed_email(user.access_token)
    if email is None:
        raise ApiError(403, "email_not_verified", "Confirm your email address first")
    if email != invitation.email:
        raise ApiError(
            403, "invitation_email_mismatch", "This invitation was sent to a different email"
        )

    tenant_id = invitation.tenant_id
    async with tenant_session(sessions, user_id=user.id, tenant_id=tenant_id) as session:
        await organizations.lock(session, tenant_id)
        # Look again: it may have been used or withdrawn since the first check.
        current = await invitations.find_usable(session, token_hash, for_update=True)
        if current is None:
            raise not_found
        existing = await organizations.get_member(session, tenant_id, user.id)
        if existing is None:
            await organizations.add_member(session, tenant_id, user.id, Role(current.role))
        elif existing.status != "active":
            raise not_found
        current.accepted_at = datetime.now(UTC)
        await audit.record(
            session,
            tenant_id=tenant_id,
            actor_id=user.id,
            action="invitation.accepted",
            target_type="invitation",
            target_id=current.id,
        )
        rows = await organizations.list_for_user(session, user.id)
        joined = next((row for row in rows if row.id == tenant_id), None)
        if joined is None:  # the organization is suspended
            raise not_found
        return WorkspaceOut(name=joined.name, slug=joined.slug, role=Role(joined.role))
