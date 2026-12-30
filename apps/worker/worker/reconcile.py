"""Finds what a crash left behind: deletes that gave up, and files that no document owns."""

import logging
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

from knowledgeos_common.storage import Storage
from knowledgeos_db import tenant_session
from knowledgeos_db.models import DocumentVersion, IngestionJob
from knowledgeos_db.session import SessionFactory
from sqlalchemy import func, select, update

logger = logging.getLogger("worker.reconcile")

# Longer than any upload or job takes, so a file still on its way is never mistaken for a leftover.
LEFT_OVER_AFTER = timedelta(hours=24)
DELETE_AGAIN_AFTER = timedelta(hours=1)

UUID_PATTERN = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
KEY = re.compile(
    f"(?P<upload>uploads/)?(?P<tenant>{UUID_PATTERN})/documents/{UUID_PATTERN}"
    f"/versions/(?P<version>{UUID_PATTERN})/(original|normalized\\.json)"
)


async def restart_deletes(sessions: SessionFactory) -> int:
    """A person was told that the document is gone, so its delete never gives up for good."""
    async with sessions() as session, session.begin():
        found = await session.scalars(
            update(IngestionJob)
            .where(
                IngestionJob.kind == "delete",
                IngestionJob.status == "dead",
                IngestionJob.finished_at < func.now() - DELETE_AGAIN_AFTER,
            )
            .values(status="queued", attempt_count=0, run_after=func.now(), finished_at=None)
            .returning(IngestionJob.id)
        )
        count = len(found.all())
    if count:
        logger.warning("deletes started again", extra={"count": count})
    return count


async def remove_orphaned_files(
    sessions: SessionFactory, storage: Storage, *, now: datetime | None = None
) -> int:
    """Safe to repeat and to interrupt. Anything that isn't clearly ours is left alone."""
    before = (now or datetime.now(UTC)) - LEFT_OVER_AFTER
    removed = unknown = 0
    async for page in storage.list_files():
        by_tenant: dict[UUID, list[tuple[UUID, bool, str]]] = {}
        for file in page:
            if file.modified >= before:
                continue
            if match := KEY.fullmatch(file.key):
                by_tenant.setdefault(UUID(match["tenant"]), []).append(
                    (UUID(match["version"]), bool(match["upload"]), file.key)
                )
            else:
                unknown += 1
        for tenant_id, files in by_tenant.items():
            orphans = await _orphans(sessions, tenant_id, files)
            if orphans is None:
                unknown += len(files)
                continue
            for key in orphans:
                await storage.delete(key)
                removed += 1
    if removed or unknown:
        logger.info("files checked", extra={"removed": removed, "not_ours": unknown})
    return removed


async def _orphans(
    sessions: SessionFactory, tenant_id: UUID, files: list[tuple[UUID, bool, str]]
) -> list[str] | None:
    """None when this database doesn't know the organization: another one may own its files."""
    async with tenant_session(sessions, tenant_id=tenant_id) as session:
        if not await session.scalar(select(func.app_tenant_exists())):
            return None
        rows = await session.execute(
            select(DocumentVersion.id, DocumentVersion.status).where(
                DocumentVersion.tenant_id == tenant_id,
                DocumentVersion.id.in_({version for version, _, _ in files}),
            )
        )
        status = {version: found for version, found in rows}
    return [
        key
        for version, is_upload, key in files
        # An accepted file was copied to its final place, so what it was copied from can go.
        if version not in status or (is_upload and status[version] != "pending_upload")
    ]
