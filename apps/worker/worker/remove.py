"""Deletes a document for good: old citations, then files, then every row.

The document is already hidden when this starts. Each step can be repeated, because a worker can
die at any point. The rows go last: they say which files there are.
"""

from knowledgeos_common.storage import Storage, normalized_key, upload_key
from knowledgeos_db.models import Document, DocumentVersion, MessageCitation
from knowledgeos_db.session import SessionFactory
from sqlalchemy import delete, select, update

from worker.queue import Job, enter_stage, holding


async def remove_document(sessions: SessionFactory, storage: Storage, job: Job) -> None:
    await enter_stage(sessions, job, "citations")
    async with holding(sessions, job) as session:
        # The answers stay. What they show of this document goes.
        await session.execute(
            update(MessageCitation)
            .where(
                MessageCitation.tenant_id == job.tenant_id,
                MessageCitation.document_id == job.document_id,
            )
            .values(document_title="", heading=None, snippet=None, page_start=None, page_end=None)
        )
        versions = (
            await session.execute(
                select(DocumentVersion.id, DocumentVersion.storage_key).where(
                    DocumentVersion.tenant_id == job.tenant_id,
                    DocumentVersion.document_id == job.document_id,
                )
            )
        ).all()

    await enter_stage(sessions, job, "files")
    for version_id, key in versions:
        await storage.delete(upload_key(key))
        await storage.delete(key)
        await storage.delete(normalized_key(job.tenant_id, job.document_id, version_id))

    await enter_stage(sessions, job, "rows")
    async with holding(sessions, job) as session:
        # Versions, sections, chunks and jobs go with it, this job too. The audit log remembers.
        await session.execute(
            delete(Document).where(
                Document.tenant_id == job.tenant_id,
                Document.id == job.document_id,
                Document.deleted_at.is_not(None),
            )
        )
