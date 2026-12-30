from uuid import UUID

from fastapi import APIRouter

from app.core.dependencies import AdminWorkspace, Membership, Settings
from app.core.pagination import Page, Paging
from app.schemas.documents import (
    CollectionCreate,
    CollectionListItem,
    CollectionMemberOut,
    CollectionMemberPut,
    CollectionOut,
    CollectionUpdate,
    PrivateCollectionOut,
)
from app.services import collections

router = APIRouter(prefix="/orgs/{slug}/collections", tags=["collections"])


@router.get("")
async def list_collections(workspace: Membership, page: Paging) -> Page[CollectionListItem]:
    return await collections.list_readable(workspace, page)


@router.post("", status_code=201)
async def create_collection(
    workspace: Membership, settings: Settings, body: CollectionCreate
) -> CollectionOut:
    return await collections.create(workspace, settings, body)


@router.get("/private")
async def list_private_collections(
    workspace: AdminWorkspace, page: Paging
) -> Page[PrivateCollectionOut]:
    return await collections.list_private(workspace, page)


@router.get("/{collection_id}")
async def get_collection(workspace: Membership, collection_id: UUID) -> CollectionOut:
    return await collections.get(workspace, collection_id)


@router.patch("/{collection_id}")
async def update_collection(
    workspace: Membership, collection_id: UUID, body: CollectionUpdate
) -> CollectionOut:
    return await collections.change(workspace, collection_id, body)


@router.delete("/{collection_id}", status_code=204)
async def delete_collection(workspace: Membership, collection_id: UUID) -> None:
    await collections.remove(workspace, collection_id)


@router.get("/{collection_id}/members")
async def list_collection_members(
    workspace: Membership, collection_id: UUID
) -> list[CollectionMemberOut]:
    return await collections.list_members(workspace, collection_id)


@router.put("/{collection_id}/members/{user_id}", status_code=204)
async def set_collection_access(
    workspace: Membership, collection_id: UUID, user_id: UUID, body: CollectionMemberPut
) -> None:
    await collections.grant(workspace, collection_id, user_id, body.access_level)


@router.delete("/{collection_id}/members/{user_id}", status_code=204)
async def remove_collection_access(
    workspace: Membership, collection_id: UUID, user_id: UUID
) -> None:
    await collections.revoke(workspace, collection_id, user_id)
