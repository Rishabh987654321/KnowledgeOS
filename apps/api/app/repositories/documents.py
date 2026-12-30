from collections.abc import Sequence
from typing import Any
from uuid import UUID

from knowledgeos_common.titles import title_from_filename
from knowledgeos_db.models import Collection, Document, DocumentVersion, IngestionJob
from sqlalchemy import Row, delete, exists, func, or_, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageRequest
from app.repositories.collections import UPLOAD_USABLE_FOR, granted, live_document, readable

type AnyRow = Row[*tuple[Any, ...]]


async def count_live(session: AsyncSession, tenant_id: UUID) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(Document)
        .where(Document.tenant_id == tenant_id, live_document())
    )
    return count or 0


async def count_by_status(session: AsyncSession, tenant_id: UUID, user_id: UUID) -> dict[str, int]:
    """Only documents this person may read, by the same status the list shows."""
    shown = _documents(tenant_id, user_id).subquery()
    rows = await session.execute(select(shown.c.status, func.count()).group_by(shown.c.status))
    return {status: count for status, count in rows}


def _shown_version() -> Any:
    """A replacement that was started and never finished stops showing once it can't be finished."""
    return or_(
        DocumentVersion.status != "pending_upload",
        DocumentVersion.created_at > func.now() - UPLOAD_USABLE_FOR,
    )


def _latest_version_id() -> Any:
    return (
        select(DocumentVersion.id)
        .where(
            DocumentVersion.tenant_id == Document.tenant_id,
            DocumentVersion.document_id == Document.id,
            _shown_version(),
        )
        .order_by(DocumentVersion.version_number.desc())
        .limit(1)
        .correlate(Document)
        .scalar_subquery()
    )


def _latest_job(column: Any) -> Any:
    return (
        select(column)
        .where(
            IngestionJob.tenant_id == DocumentVersion.tenant_id,
            IngestionJob.version_id == DocumentVersion.id,
        )
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
        .correlate(DocumentVersion)
        .scalar_subquery()
    )


def _reindex_job(column: Any) -> Any:
    """Of the active version's newest job. Its status is only of interest if it is a reindex."""
    return (
        select(column)
        .where(
            IngestionJob.tenant_id == Document.tenant_id,
            IngestionJob.version_id == Document.current_version_id,
        )
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
        .correlate(Document)
        .scalar_subquery()
    )


def _documents(tenant_id: UUID, user_id: UUID) -> Any:
    """Documents this person may read, each with its latest version."""
    return (
        select(
            Document.id,
            Document.title,
            Document.collection_id,
            Collection.name.label("collection_name"),
            Document.uploaded_by,
            Document.created_at,
            Document.current_version_id,
            DocumentVersion.id.label("version_id"),
            DocumentVersion.version_number,
            DocumentVersion.original_filename,
            DocumentVersion.mime_type,
            DocumentVersion.size_bytes,
            DocumentVersion.page_count,
            DocumentVersion.status,
            DocumentVersion.error_code,
            _latest_job(IngestionJob.id).label("job_id"),
            _latest_job(IngestionJob.stage).label("stage"),
            _reindex_job(IngestionJob.id).label("reindex_id"),
            _reindex_job(IngestionJob.kind).label("reindex_kind"),
            _reindex_job(IngestionJob.status).label("reindex_status"),
            Collection.visibility,
            Collection.created_by,
            granted(user_id),
        )
        .join(
            Collection,
            (Collection.tenant_id == Document.tenant_id)
            & (Collection.id == Document.collection_id),
        )
        .join(DocumentVersion, DocumentVersion.id == _latest_version_id())
        .where(Document.tenant_id == tenant_id, readable(user_id), live_document())
    )


async def list_readable(
    session: AsyncSession,
    tenant_id: UUID,
    user_id: UUID,
    page: PageRequest,
    *,
    collection_id: UUID | None,
    status: str | None,
    search: str | None,
) -> Sequence[AnyRow]:
    """Newest first."""
    query = (
        _documents(tenant_id, user_id)
        .order_by(Document.created_at.desc(), Document.id.desc())
        .limit(page.limit + 1)
    )
    if collection_id:
        query = query.where(Document.collection_id == collection_id)
    if status:
        query = query.where(DocumentVersion.status == status)
    if search:
        query = query.where(Document.title.icontains(search, autoescape=True))
    if page.after:
        query = query.where(tuple_(Document.created_at, Document.id) < page.after)
    rows: Sequence[AnyRow] = (await session.execute(query)).all()
    return rows


async def get_readable(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, document_id: UUID
) -> AnyRow | None:
    query = _documents(tenant_id, user_id).where(Document.id == document_id)
    row: AnyRow | None = (await session.execute(query)).one_or_none()
    return row


async def list_versions(
    session: AsyncSession, tenant_id: UUID, document_id: UUID
) -> Sequence[DocumentVersion]:
    return (
        await session.scalars(
            select(DocumentVersion)
            .where(
                DocumentVersion.tenant_id == tenant_id,
                DocumentVersion.document_id == document_id,
                _shown_version(),
            )
            .order_by(DocumentVersion.version_number.desc())
        )
    ).all()


async def create_with_version(
    session: AsyncSession, document: Document, version: DocumentVersion
) -> None:
    session.add(document)
    await session.flush()
    session.add(version)
    await session.flush()


async def lock(session: AsyncSession, tenant_id: UUID, document_id: UUID) -> bool:
    found = await session.scalar(
        select(Document.id)
        .where(
            Document.tenant_id == tenant_id,
            Document.id == document_id,
            Document.deleted_at.is_(None),
        )
        .with_for_update()
    )
    return found is not None


async def add_version(session: AsyncSession, version: DocumentVersion) -> None:
    """Numbers it after every other one, also one that isn't shown. Lock the document first."""
    highest = await session.scalar(
        select(func.max(DocumentVersion.version_number)).where(
            DocumentVersion.tenant_id == version.tenant_id,
            DocumentVersion.document_id == version.document_id,
        )
    )
    version.version_number = (highest or 0) + 1
    session.add(version)
    await session.flush()


async def set_active(session: AsyncSession, tenant_id: UUID, version: DocumentVersion) -> None:
    await session.execute(
        update(Document)
        .where(Document.tenant_id == tenant_id, Document.id == version.document_id)
        .values(current_version_id=version.id, title=title_from_filename(version.original_filename))
    )


async def hide(session: AsyncSession, tenant_id: UUID, document_id: UUID) -> None:
    await session.execute(
        update(Document)
        .where(Document.tenant_id == tenant_id, Document.id == document_id)
        .values(deleted_at=func.now())
    )


async def get_upload(
    session: AsyncSession, tenant_id: UUID, version_id: UUID, *, for_update: bool = False
) -> AnyRow | None:
    """A version with its document's collection. `usable` is false once the upload is too old."""
    query = (
        select(
            DocumentVersion,
            Document.collection_id,
            (DocumentVersion.created_at > func.now() - UPLOAD_USABLE_FOR).label("usable"),
        )
        .join(
            Document,
            (Document.tenant_id == DocumentVersion.tenant_id)
            & (Document.id == DocumentVersion.document_id),
        )
        .where(
            DocumentVersion.tenant_id == tenant_id,
            DocumentVersion.id == version_id,
            Document.deleted_at.is_(None),
        )
    )
    if for_update:
        query = query.with_for_update(of=DocumentVersion)
    return (await session.execute(query)).one_or_none()


async def queue_version(
    session: AsyncSession, tenant_id: UUID, version: DocumentVersion, content_hash: str
) -> IngestionJob:
    await session.execute(
        update(DocumentVersion)
        .where(DocumentVersion.tenant_id == tenant_id, DocumentVersion.id == version.id)
        .values(status="queued", content_hash=content_hash)
    )
    return await queue_job(session, tenant_id, version.document_id, version.id, kind="ingest")


async def queue_job(
    session: AsyncSession, tenant_id: UUID, document_id: UUID, version_id: UUID | None, *, kind: str
) -> IngestionJob:
    """A version can have only one live job: a second one fails on a unique index."""
    job = IngestionJob(
        tenant_id=tenant_id, document_id=document_id, version_id=version_id, kind=kind
    )
    session.add(job)
    await session.flush()
    await session.refresh(job)
    return job


async def get_job(session: AsyncSession, tenant_id: UUID, job_id: UUID) -> IngestionJob | None:
    return await session.scalar(
        select(IngestionJob).where(IngestionJob.tenant_id == tenant_id, IngestionJob.id == job_id)
    )


async def queue_again(session: AsyncSession, tenant_id: UUID, dead: IngestionJob) -> IngestionJob:
    """A new job, so the failed one stays as history."""
    job = await queue_job(session, tenant_id, dead.document_id, dead.version_id, kind=dead.kind)
    await session.execute(
        update(DocumentVersion)
        .where(
            DocumentVersion.tenant_id == tenant_id,
            DocumentVersion.id == dead.version_id,
            DocumentVersion.status == "failed",
        )
        .values(status="queued", error_code=None)
    )
    return job


async def latest_job(
    session: AsyncSession, tenant_id: UUID, version_id: UUID
) -> IngestionJob | None:
    return await session.scalar(
        select(IngestionJob)
        .where(IngestionJob.tenant_id == tenant_id, IngestionJob.version_id == version_id)
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
    )


async def discard_unfinished(
    session: AsyncSession, tenant_id: UUID, version_id: UUID, document_id: UUID
) -> None:
    """Forget an upload that never became a file, and its document if it has no other version."""
    await session.execute(
        delete(DocumentVersion).where(
            DocumentVersion.tenant_id == tenant_id,
            DocumentVersion.id == version_id,
            DocumentVersion.status == "pending_upload",
        )
    )
    await session.execute(
        delete(Document).where(
            Document.tenant_id == tenant_id,
            Document.id == document_id,
            ~exists().where(
                DocumentVersion.tenant_id == tenant_id, DocumentVersion.document_id == document_id
            ),
        )
    )
