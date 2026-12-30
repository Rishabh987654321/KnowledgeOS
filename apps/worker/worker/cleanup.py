"""Removes uploads that were started and never finished."""

import logging

from knowledgeos_common.storage import Storage, upload_key
from knowledgeos_db import tenant_session
from knowledgeos_db.models import Document, DocumentVersion
from knowledgeos_db.session import SessionFactory
from sqlalchemy import delete, exists, func, select, text

logger = logging.getLogger("worker.cleanup")

ABANDONED_AFTER = text("interval '24 hours'")
BATCH = 100


async def remove_abandoned_uploads(sessions: SessionFactory, storage: Storage) -> int:
    """Safe to repeat and to interrupt: files go first, so a crash leaves a row to find again.

    An upload can only be completed in its first hour, so nothing here can still be in use.
    """
    abandoned = (
        DocumentVersion.status == "pending_upload",
        DocumentVersion.created_at < func.now() - ABANDONED_AFTER,
    )
    async with sessions() as session:
        found = (
            await session.execute(
                select(
                    DocumentVersion.id,
                    DocumentVersion.tenant_id,
                    DocumentVersion.document_id,
                    DocumentVersion.storage_key,
                )
                .where(*abandoned)
                .order_by(DocumentVersion.created_at)
                .limit(BATCH)
            )
        ).all()

    for version_id, tenant_id, document_id, key in found:
        await storage.delete(upload_key(key))
        await storage.delete(key)  # in case "complete" stopped between copying and saving
        async with tenant_session(sessions, tenant_id=tenant_id) as session:
            await session.execute(
                delete(DocumentVersion).where(
                    DocumentVersion.tenant_id == tenant_id,
                    DocumentVersion.id == version_id,
                    *abandoned,
                )
            )
            await session.execute(
                delete(Document).where(
                    Document.tenant_id == tenant_id,
                    Document.id == document_id,
                    ~exists().where(
                        DocumentVersion.tenant_id == tenant_id,
                        DocumentVersion.document_id == document_id,
                    ),
                )
            )
    if found:
        logger.info("abandoned uploads removed", extra={"count": len(found)})
    return len(found)
