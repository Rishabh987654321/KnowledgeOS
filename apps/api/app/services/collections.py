from typing import Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.core.access import Access, collection_access
from app.core.config import ApiSettings
from app.core.dependencies import Workspace, ensure_role
from app.core.errors import ApiError
from app.core.pagination import Page, PageRequest, encode_cursor, to_page
from app.core.roles import Role
from app.repositories import audit, collections, organizations
from app.schemas.documents import (
    CollectionCreate,
    CollectionListItem,
    CollectionMemberOut,
    CollectionOut,
    CollectionUpdate,
    PrivateCollectionOut,
)
from app.services.limits import Action, spend


def not_found() -> ApiError:
    return ApiError(404, "collection_not_found", "Collection not found")


def access_of(workspace: Workspace, row: Any) -> Access | None:
    return collection_access(
        role=workspace.role,
        user_id=workspace.user.id,
        visibility=row.visibility,
        created_by=row.created_by,
        granted=row.granted,
    )


async def require_access(workspace: Workspace, collection_id: UUID, minimum: Access) -> Any:
    """The shared collection check. No access looks the same as no collection."""
    row = await collections.get(
        workspace.session, workspace.tenant_id, collection_id, workspace.user.id
    )
    access = access_of(workspace, row) if row else None
    if access is None:
        raise not_found()
    if not access.at_least(minimum):
        raise ApiError(403, "insufficient_access", f"This needs {minimum} access to the collection")
    return row


def _out(workspace: Workspace, row: Any) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "visibility": row.visibility,
        "access": access_of(workspace, row),
        "created_at": row.created_at,
    }


async def _audit(
    workspace: Workspace,
    action: str,
    collection_id: UUID,
    details: dict[str, str] | None = None,
) -> None:
    await audit.record(
        workspace.session,
        tenant_id=workspace.tenant_id,
        actor_id=workspace.user.id,
        action=action,
        target_type="collection",
        target_id=collection_id,
        details=details,
    )


async def list_readable(workspace: Workspace, page: PageRequest) -> Page[CollectionListItem]:
    rows = await collections.list_readable(
        workspace.session, workspace.tenant_id, workspace.user.id, page
    )
    shown = rows[: page.limit]
    more = len(rows) > page.limit
    return Page(
        items=[
            CollectionListItem(**_out(workspace, row), document_count=row.document_count)
            for row in shown
        ],
        next_cursor=encode_cursor(shown[-1].created_at, shown[-1].id) if more else None,
    )


async def list_private(workspace: Workspace, page: PageRequest) -> Page[PrivateCollectionOut]:
    rows = await collections.list_private(
        workspace.session, workspace.tenant_id, workspace.user.id, page
    )
    return to_page(list(rows), page, item=PrivateCollectionOut, key=("created_at", "id"))


async def get(workspace: Workspace, collection_id: UUID) -> CollectionOut:
    row = await require_access(workspace, collection_id, Access.read)
    return CollectionOut(**_out(workspace, row))


def _explain(exc: IntegrityError) -> ApiError | None:
    if "collections_shared_name" in str(exc.orig):
        return ApiError(409, "name_taken", "A shared collection already has that name")
    if "documents_tenant_id_collection_id_fkey" in str(exc.orig):
        return ApiError(409, "collection_not_empty", "Only an empty collection can be deleted")
    return None


async def create(
    workspace: Workspace, settings: ApiSettings, body: CollectionCreate
) -> CollectionOut:
    ensure_role(workspace.role, Role.member)
    await spend(workspace.session, workspace.user.id, settings, Action.collection)
    try:
        collection_id = await collections.create(
            workspace.session,
            tenant_id=workspace.tenant_id,
            name=body.name,
            description=body.description or None,
            visibility=body.visibility,
            created_by=workspace.user.id,
        )
    except IntegrityError as exc:
        raise _explain(exc) or exc from exc
    if body.visibility == "private":
        await collections.grant(
            workspace.session,
            workspace.tenant_id,
            collection_id,
            workspace.user.id,
            Access.manage,
        )
    await _audit(workspace, "collection.created", collection_id, {"visibility": body.visibility})
    return await get(workspace, collection_id)


async def change(
    workspace: Workspace, collection_id: UUID, body: CollectionUpdate
) -> CollectionOut:
    before = await require_access(workspace, collection_id, Access.manage)
    values = body.model_dump(exclude_unset=True)
    # A description can be cleared. A name or visibility can't.
    values = {k: v or None for k, v in values.items() if v is not None or k == "description"}
    if not values:
        return CollectionOut(**_out(workspace, before))
    if values.get("visibility") == "private" and before.visibility == "org":
        # Whoever makes it private keeps managing it, and so does its creator if still here.
        for user_id in {workspace.user.id, before.created_by}:
            member = await organizations.get_member(workspace.session, workspace.tenant_id, user_id)
            if member:
                await collections.grant(
                    workspace.session, workspace.tenant_id, collection_id, user_id, Access.manage
                )
    try:
        await collections.change(workspace.session, workspace.tenant_id, collection_id, values)
    except IntegrityError as exc:
        raise _explain(exc) or exc from exc
    details = {"changed": ",".join(sorted(values))}
    if "visibility" in values:
        details |= {"from": before.visibility, "to": values["visibility"]}
    await _audit(workspace, "collection.updated", collection_id, details)
    return await get(workspace, collection_id)


async def remove(workspace: Workspace, collection_id: UUID) -> None:
    await require_access(workspace, collection_id, Access.manage)
    try:
        await collections.remove(workspace.session, workspace.tenant_id, collection_id)
    except IntegrityError as exc:
        raise _explain(exc) or exc from exc
    await _audit(workspace, "collection.deleted", collection_id)


async def _require_access_control(workspace: Workspace, collection_id: UUID) -> None:
    """Admins may see and change who has access even where they can't read. It is audited."""
    if workspace.role.at_least(Role.admin):
        row = await collections.get(
            workspace.session, workspace.tenant_id, collection_id, workspace.user.id
        )
        if row is None:
            raise not_found()
    else:
        await require_access(workspace, collection_id, Access.manage)


async def list_members(workspace: Workspace, collection_id: UUID) -> list[CollectionMemberOut]:
    await _require_access_control(workspace, collection_id)
    rows = await collections.list_members(workspace.session, workspace.tenant_id, collection_id)
    return [CollectionMemberOut.model_validate(row, from_attributes=True) for row in rows]


async def grant(workspace: Workspace, collection_id: UUID, user_id: UUID, level: Access) -> None:
    await _require_access_control(workspace, collection_id)
    member = await organizations.get_member(workspace.session, workspace.tenant_id, user_id)
    if member is None:
        raise ApiError(404, "member_not_found", "Member not found")
    await collections.grant(workspace.session, workspace.tenant_id, collection_id, user_id, level)
    await _audit(
        workspace,
        "collection.access_granted",
        collection_id,
        {"user_id": str(user_id), "level": level},
    )


async def revoke(workspace: Workspace, collection_id: UUID, user_id: UUID) -> None:
    await _require_access_control(workspace, collection_id)
    if not await collections.revoke(workspace.session, workspace.tenant_id, collection_id, user_id):
        raise ApiError(404, "member_not_found", "Member not found")
    await _audit(workspace, "collection.access_revoked", collection_id, {"user_id": str(user_id)})
