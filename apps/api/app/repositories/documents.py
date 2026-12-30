from collections.abc import Sequence
from typing import Any
from uuid import UUID

from knowledgeos_db.models import Collection, Document, DocumentVersion, IngestionJob
from sqlalchemy import Row, delete, exists, func, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageRequest
from app.repositories.collections import UPLOAD_USABLE_FOR, live_document, readable

type AnyRow = Row[*tuple[Any, ...]]


async def count_live(session: AsyncSession, tenant_id: UUID) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(Document)
        .where(Document.tenant_id == tenant_id, live_document())
    )
    return count or 0


def _latest_version_id() -> Any:
    return (
        select(DocumentVersion.id)
        .where(
            DocumentVersion.tenant_id == Document.tenant_id,
            DocumentVersion.document_id == Document.id,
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
                DocumentVersion.tenant_id == tenant_id, DocumentVersion.document_id == document_id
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
    job = IngestionJob(
        tenant_id=tenant_id,
        document_id=version.document_id,
        version_id=version.id,
        kind="ingest",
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
    """A new job, so the failed one stays as history. A version can have only one live job: a
    second request at the same moment fails on that unique index."""
    job = IngestionJob(
        tenant_id=tenant_id,
        document_id=dead.document_id,
        version_id=dead.version_id,
        kind=dead.kind,
    )
    session.add(job)
    await session.flush()
    await session.refresh(job)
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
