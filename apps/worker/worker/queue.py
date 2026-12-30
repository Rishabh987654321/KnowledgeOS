"""The job queue, kept in PostgreSQL. See "Claiming a job" in docs/Database.md.

A worker leases a job for a few minutes and keeps renewing the lease. If the worker dies, the lease
runs out and another one takes over. `attempt_count` goes up with each claim, so it also tells a
worker that was only slow, not dead, that the job is no longer its own.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol
from uuid import UUID

from knowledgeos_db import tenant_session
from knowledgeos_db.models import DocumentVersion, IngestionJob
from knowledgeos_db.session import SessionFactory
from sqlalchemy import ColumnElement, case, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

LEASE = timedelta(minutes=5)
FIRST_RETRY = timedelta(seconds=30)
LONGEST_RETRY = timedelta(hours=1)
# A job left behind by a worker that died on the last allowed attempt.
WORKER_LOST = "worker_lost"

CLAIM = text("""
    UPDATE ingestion_jobs SET status = 'running', attempt_count = attempt_count + 1,
           lease_expires_at = now() + :lease, stage = NULL
    WHERE id = (
      SELECT id FROM ingestion_jobs
      WHERE attempt_count < max_attempts AND run_after <= now()
        AND kind IN ('ingest', 'reindex')
        AND (status = 'queued' OR (status = 'running' AND lease_expires_at < now()))
      ORDER BY run_after FOR UPDATE SKIP LOCKED LIMIT 1)
    RETURNING id, tenant_id, document_id, version_id, attempt_count, max_attempts
""")


class LeaseLostError(Exception):
    """Another worker has the job now. Nothing more may be written for it."""


@dataclass(frozen=True)
class Job:
    id: UUID
    tenant_id: UUID
    document_id: UUID
    version_id: UUID
    attempt: int
    max_attempts: int


class JobQueue(Protocol):
    """Where the next job comes from. Another queue, such as Cloudflare Queues, would replace only
    this. Leases and results stay in PostgreSQL, so that a document's new chunks and its finished
    job are saved together or not at all."""

    async def claim(self) -> Job | None: ...


class PostgresJobQueue:
    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def claim(self) -> Job | None:
        return await claim(self._sessions)


async def claim(sessions: SessionFactory) -> Job | None:
    async with sessions() as session, session.begin():
        row = (await session.execute(CLAIM, {"lease": LEASE})).one_or_none()
    return Job(*row) if row else None


def _mine(job: Job) -> tuple[ColumnElement[bool], ...]:
    return (
        IngestionJob.tenant_id == job.tenant_id,
        IngestionJob.id == job.id,
        IngestionJob.status == "running",
        IngestionJob.attempt_count == job.attempt,
    )


@asynccontextmanager
async def holding(sessions: SessionFactory, job: Job) -> AsyncIterator[AsyncSession]:
    """A transaction in the job's tenant that can only happen while the job is still ours."""
    async with tenant_session(sessions, tenant_id=job.tenant_id) as session:
        held = await session.scalar(select(IngestionJob.id).where(*_mine(job)).with_for_update())
        if held is None:
            raise LeaseLostError
        yield session


async def renew(sessions: SessionFactory, job: Job) -> None:
    async with holding(sessions, job) as session:
        await _set(session, job, lease_expires_at=func.now() + LEASE)


async def enter_stage(sessions: SessionFactory, job: Job, stage: str) -> None:
    async with holding(sessions, job) as session:
        await _set(session, job, stage=stage, lease_expires_at=func.now() + LEASE)


async def _set(session: AsyncSession, job: Job, **values: object) -> None:
    await session.execute(update(IngestionJob).where(*_mine(job)).values(**values))


async def set_version_status(
    session: AsyncSession, job: Job, status: str, error_code: str | None = None
) -> None:
    """Never touches a version that is ready: a failed reindex must not hide a working one."""
    await session.execute(
        update(DocumentVersion)
        .where(
            DocumentVersion.tenant_id == job.tenant_id,
            DocumentVersion.id == job.version_id,
            DocumentVersion.status != "ready",
        )
        .values(status=status, error_code=error_code)
    )


async def finish(session: AsyncSession, job: Job) -> None:
    await _set(
        session,
        job,
        status="succeeded",
        finished_at=func.now(),
        lease_expires_at=None,
        last_error_code=None,
    )


async def fail(sessions: SessionFactory, job: Job, code: str) -> None:
    """For good. The document shows as failed, with this reason."""
    async with holding(sessions, job) as session:
        await _set(
            session,
            job,
            status="dead",
            finished_at=func.now(),
            lease_expires_at=None,
            last_error_code=code,
        )
        await set_version_status(session, job, "failed", code)


async def retry_later(sessions: SessionFactory, job: Job, code: str) -> None:
    if job.attempt >= job.max_attempts:
        await fail(sessions, job, code)
        return
    wait = min(FIRST_RETRY * 4 ** (job.attempt - 1), LONGEST_RETRY)
    async with holding(sessions, job) as session:
        await _set(
            session,
            job,
            status="queued",
            run_after=func.now() + wait,
            lease_expires_at=None,
            last_error_code=code,
        )
        await set_version_status(session, job, "queued")


async def give_back(
    sessions: SessionFactory, job: Job, *, code: str | None = None, until_tomorrow: bool = False
) -> None:
    """Return a job through no fault of its own, so the attempt doesn't count.

    `until_tomorrow` waits for the daily quota, which resets at 00:00 UTC.
    """
    tomorrow = text("date_trunc('day', now(), 'UTC') + interval '1 day 5 minutes'")
    async with holding(sessions, job) as session:
        await _set(
            session,
            job,
            status="queued",
            attempt_count=case(
                (IngestionJob.attempt_count > 0, IngestionJob.attempt_count - 1), else_=0
            ),
            run_after=tomorrow if until_tomorrow else func.now(),
            lease_expires_at=None,
            last_error_code=code,
        )
        await set_version_status(session, job, "queued")


async def bury_lost_jobs(sessions: SessionFactory) -> int:
    """Jobs whose worker died on the last attempt. Nobody can claim those, so end them here."""
    async with sessions() as session:
        lost = (
            await session.execute(
                select(
                    IngestionJob.id,
                    IngestionJob.tenant_id,
                    IngestionJob.document_id,
                    IngestionJob.version_id,
                    IngestionJob.attempt_count,
                    IngestionJob.max_attempts,
                ).where(
                    IngestionJob.status == "running",
                    IngestionJob.kind.in_(("ingest", "reindex")),
                    IngestionJob.lease_expires_at < func.now(),
                    IngestionJob.attempt_count >= IngestionJob.max_attempts,
                )
            )
        ).all()
    for job_id, tenant_id, document_id, version_id, attempt, max_attempts in lost:
        assert version_id  # noqa: S101 -- only delete jobs have none
        job = Job(job_id, tenant_id, document_id, version_id, attempt, max_attempts)
        await fail(sessions, job, WORKER_LOST)
    return len(lost)
