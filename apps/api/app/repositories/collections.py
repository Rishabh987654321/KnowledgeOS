from collections.abc import Sequence
from typing import Any
from uuid import UUID

from knowledgeos_db.models import (
    Collection,
    CollectionMember,
    Document,
    DocumentVersion,
    OrganizationMember,
    User,
)
from sqlalchemy import (
    ColumnElement,
    Row,
    and_,
    delete,
    exists,
    func,
    or_,
    select,
    text,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageRequest

type AnyRow = Row[*tuple[Any, ...]]

# An upload can be completed for an hour. After that it is dead, so it is neither shown nor counted.
UPLOAD_USABLE_FOR = text("interval '1 hour'")


def live_document() -> ColumnElement[bool]:
    """Documents that exist as far as people are concerned."""
    return and_(
        Document.deleted_at.is_(None),
        exists()
        .where(
            DocumentVersion.tenant_id == Document.tenant_id,
            DocumentVersion.document_id == Document.id,
            or_(
                DocumentVersion.status != "pending_upload",
                DocumentVersion.created_at > func.now() - UPLOAD_USABLE_FOR,
            ),
        )
        .correlate(Document),
    )


def readable(user_id: UUID) -> ColumnElement[bool]:
    """Collections this person may read. The same rule as in the retrieval SQL."""
    return or_(
        Collection.visibility == "org",
        exists()
        .where(
            CollectionMember.tenant_id == Collection.tenant_id,
            CollectionMember.collection_id == Collection.id,
            CollectionMember.user_id == user_id,
        )
        .correlate(Collection),
    )


def _granted(user_id: UUID) -> Any:
    return (
        select(CollectionMember.access_level)
        .where(
            CollectionMember.tenant_id == Collection.tenant_id,
            CollectionMember.collection_id == Collection.id,
            CollectionMember.user_id == user_id,
        )
        .scalar_subquery()
        .label("granted")
    )


async def get(
    session: AsyncSession, tenant_id: UUID, collection_id: UUID, user_id: UUID
) -> AnyRow | None:
    """Finds it whether or not this person has access: callers must check `granted`."""
    return (
        await session.execute(
            select(
                Collection.id,
                Collection.name,
                Collection.description,
                Collection.visibility,
                Collection.created_by,
                Collection.created_at,
                _granted(user_id),
            ).where(Collection.tenant_id == tenant_id, Collection.id == collection_id)
        )
    ).one_or_none()


async def list_readable(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, page: PageRequest
) -> Sequence[AnyRow]:
    documents = (
        select(func.count())
        .select_from(Document)
        .where(
            Document.tenant_id == Collection.tenant_id,
            Document.collection_id == Collection.id,
            live_document(),
        )
        .scalar_subquery()
        .label("document_count")
    )
    query = (
        select(
            Collection.id,
            Collection.name,
            Collection.description,
            Collection.visibility,
            Collection.created_by,
            Collection.created_at,
            _granted(user_id),
            documents,
        )
        .where(Collection.tenant_id == tenant_id, readable(user_id))
        .order_by(Collection.created_at, Collection.id)
        .limit(page.limit + 1)
    )
    if page.after:
        query = query.where(tuple_(Collection.created_at, Collection.id) > page.after)
    return (await session.execute(query)).all()


async def list_private(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, page: PageRequest
) -> Sequence[AnyRow]:
    """Names and creators only, for admins. Nothing about what is inside."""
    query = (
        select(
            Collection.id,
            Collection.name,
            Collection.created_at,
            User.email.label("created_by_email"),
            _granted(user_id).label("access"),
        )
        .join(User, User.id == Collection.created_by)
        .where(Collection.tenant_id == tenant_id, Collection.visibility == "private")
        .order_by(Collection.created_at, Collection.id)
        .limit(page.limit + 1)
    )
    if page.after:
        query = query.where(tuple_(Collection.created_at, Collection.id) > page.after)
    return (await session.execute(query)).all()


async def create(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    name: str,
    description: str | None,
    visibility: str,
    created_by: UUID,
) -> UUID:
    collection = Collection(
        tenant_id=tenant_id,
        name=name,
        description=description,
        visibility=visibility,
        created_by=created_by,
    )
    session.add(collection)
    await session.flush()
    return collection.id


async def change(
    session: AsyncSession, tenant_id: UUID, collection_id: UUID, values: dict[str, Any]
) -> None:
    await session.execute(
        update(Collection)
        .where(Collection.tenant_id == tenant_id, Collection.id == collection_id)
        .values(**values)
    )


async def remove(session: AsyncSession, tenant_id: UUID, collection_id: UUID) -> None:
    await session.execute(
        delete(Collection).where(Collection.tenant_id == tenant_id, Collection.id == collection_id)
    )


async def list_members(
    session: AsyncSession, tenant_id: UUID, collection_id: UUID
) -> Sequence[AnyRow]:
    return (
        await session.execute(
            select(
                User.id.label("user_id"),
                User.email,
                OrganizationMember.role,
                CollectionMember.access_level,
            )
            .select_from(CollectionMember)
            .join(User, User.id == CollectionMember.user_id)
            .join(
                OrganizationMember,
                and_(
                    OrganizationMember.tenant_id == CollectionMember.tenant_id,
                    OrganizationMember.user_id == CollectionMember.user_id,
                ),
            )
            .where(
                CollectionMember.tenant_id == tenant_id,
                CollectionMember.collection_id == collection_id,
            )
            .order_by(User.email)
        )
    ).all()


async def grant(
    session: AsyncSession, tenant_id: UUID, collection_id: UUID, user_id: UUID, level: str
) -> None:
    statement = insert(CollectionMember).values(
        tenant_id=tenant_id, collection_id=collection_id, user_id=user_id, access_level=level
    )
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=["tenant_id", "collection_id", "user_id"],
            set_={"access_level": statement.excluded.access_level},
        )
    )


async def revoke(
    session: AsyncSession, tenant_id: UUID, collection_id: UUID, user_id: UUID
) -> bool:
    removed = await session.scalar(
        delete(CollectionMember)
        .where(
            CollectionMember.tenant_id == tenant_id,
            CollectionMember.collection_id == collection_id,
            CollectionMember.user_id == user_id,
        )
        .returning(CollectionMember.user_id)
    )
    return removed is not None
