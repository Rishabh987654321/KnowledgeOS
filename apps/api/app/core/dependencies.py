"""The shared checks from docs/Security.md: token, user, active membership, role.

Endpoints use these and never repeat the logic.
"""

from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from knowledgeos_common.storage import Storage
from knowledgeos_db import tenant_session
from knowledgeos_db.session import SessionFactory
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import ApiSettings
from app.core.errors import ApiError
from app.core.roles import Role
from app.core.tokens import InvalidTokenError
from app.repositories import organizations, users

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    email: str
    access_token: str


@dataclass(frozen=True)
class Workspace:
    """An open transaction with the tenant context set, for an active member."""

    session: AsyncSession
    tenant_id: UUID
    name: str
    slug: str
    role: Role
    user: CurrentUser


def session_factory(request: Request) -> SessionFactory:
    factory: SessionFactory = request.app.state.session_factory
    return factory


Sessions = Annotated[SessionFactory, Depends(session_factory)]


async def current_user(
    request: Request,
    sessions: Sessions,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> CurrentUser:
    unauthenticated = ApiError(
        401, "unauthenticated", "Sign in to continue", headers={"WWW-Authenticate": "Bearer"}
    )
    if credentials is None:
        raise unauthenticated
    try:
        identity = await request.app.state.token_verifier.verify(credentials.credentials)
    except InvalidTokenError as exc:
        raise unauthenticated from exc
    async with tenant_session(sessions) as session:
        user_id = await users.find_or_create(
            session, identity.subject, identity.email, identity.issued_at
        )
    if user_id is None:  # a login from before this account was deleted
        raise unauthenticated
    return CurrentUser(id=user_id, email=identity.email, access_token=credentials.credentials)


User = Annotated[CurrentUser, Depends(current_user)]


@asynccontextmanager
async def open_workspace(
    slug: str, sessions: SessionFactory, user: CurrentUser
) -> AsyncIterator[Workspace]:
    """The one place a workspace is resolved. The tenant ID never comes from the client.

    Requests that also call storage open it more than once, so that no transaction stays open
    during the call. Every opening checks membership again.
    """
    async with tenant_session(sessions, user_id=user.id) as session:
        found = await organizations.find_active_membership(session, slug, user.id)
        if found is None:
            raise ApiError(404, "workspace_not_found", "Workspace not found")
        await organizations.enter_tenant(session, found.id)
        yield Workspace(
            session=session,
            tenant_id=found.id,
            name=found.name,
            slug=found.slug,
            role=Role(found.role),
            user=user,
        )


async def current_membership(slug: str, sessions: Sessions, user: User) -> AsyncIterator[Workspace]:
    async with open_workspace(slug, sessions, user) as workspace:
        yield workspace


# scope="function": commit before the response is sent, so a failed commit is never a success.
Membership = Annotated[Workspace, Depends(current_membership, scope="function")]


def ensure_role(role: Role, minimum: Role) -> None:
    if not role.at_least(minimum):
        raise ApiError(403, "insufficient_role", f"This needs the {minimum} role or higher")


def require_role(minimum: Role) -> Callable[..., Coroutine[Any, Any, Workspace]]:
    async def check(workspace: Membership) -> Workspace:
        ensure_role(workspace.role, minimum)
        return workspace

    return check


AdminWorkspace = Annotated[Workspace, Depends(require_role(Role.admin), scope="function")]
OwnerWorkspace = Annotated[Workspace, Depends(require_role(Role.owner), scope="function")]


def storage(request: Request) -> Storage:
    found: Storage = request.app.state.storage
    return found


def settings(request: Request) -> ApiSettings:
    found: ApiSettings = request.app.state.settings
    return found


Files = Annotated[Storage, Depends(storage)]
Settings = Annotated[ApiSettings, Depends(settings)]
