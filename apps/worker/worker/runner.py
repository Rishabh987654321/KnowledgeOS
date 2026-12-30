"""Takes jobs one after another and decides what a failure means."""

import asyncio
import logging
from contextlib import suppress

from knowledgeos_common.storage import StorageError
from knowledgeos_common.tracing import traced
from knowledgeos_rag.blocks import DocumentError
from knowledgeos_rag.embeddings import EmbeddingError, EmbeddingQuotaError
from sqlalchemy.exc import SQLAlchemyError

from worker.ingest import Tools, ingest
from worker.queue import Job, JobQueue, LeaseLostError, fail, give_back, renew, retry_later
from worker.remove import remove_document

logger = logging.getLogger("worker.jobs")

RENEW_EVERY_SECONDS = 60.0
POLL_EVERY_SECONDS = 2.0


async def run_job(tools: Tools, job: Job) -> None:
    details = {"job_id": job.id, "attempt": job.attempt}
    sessions = tools.sessions
    try:
        with traced(
            f"job {job.kind}",
            parent=True,
            job_id=str(job.id),
            job_kind=job.kind,
            tenant_id=str(job.tenant_id),
            attempt=job.attempt,
        ) as trace:
            try:
                await _with_lease(tools, job)
            except (DocumentError, EmbeddingError) as exc:
                trace.fail(exc.code)
                raise
        logger.info("job finished", extra=details)
    except LeaseLostError:
        logger.warning("job taken over by another worker", extra=details)
    except asyncio.CancelledError:
        # Shutting down. Hand the job back at once instead of letting the lease run out.
        with suppress(LeaseLostError, SQLAlchemyError, OSError):
            await give_back(sessions, job)
        raise
    except DocumentError as exc:
        logger.info("document can't be used", extra={**details, "error_code": exc.code})
        await fail(sessions, job, exc.code)
    except EmbeddingQuotaError as exc:
        logger.warning("waiting for tomorrow's quota", extra={**details, "error_code": exc.code})
        await give_back(sessions, job, code=exc.code, until_tomorrow=True)
    except (EmbeddingError, StorageError) as exc:
        code = exc.code if isinstance(exc, EmbeddingError) else "storage_unavailable"
        logger.warning("job will be retried", extra={**details, "error_code": code})
        await retry_later(sessions, job, code)
    except Exception:
        logger.exception("job failed unexpectedly", extra=details)
        await retry_later(sessions, job, "internal_error")


async def _with_lease(tools: Tools, job: Job) -> None:
    """Does the work while renewing the lease, and stops at once if the lease is lost."""
    doing = (
        remove_document(tools.sessions, tools.storage, job)
        if job.kind == "delete"
        else ingest(tools, job)
    )
    work = asyncio.create_task(doing)
    lease = asyncio.create_task(_keep_lease(tools, job))
    try:
        await asyncio.wait((work, lease), return_when=asyncio.FIRST_COMPLETED)
        if not work.done():
            lease.result()  # raises why it ended
        await work
    finally:
        for task in (work, lease):
            task.cancel()
        await asyncio.gather(work, lease, return_exceptions=True)


async def _keep_lease(tools: Tools, job: Job) -> None:
    while True:
        await asyncio.sleep(RENEW_EVERY_SECONDS)
        try:
            await renew(tools.sessions, job)
        except SQLAlchemyError, OSError:
            # The lease outlasts several of these, so a short database outage does no harm.
            logger.warning("lease not renewed", extra={"job_id": job.id})


async def take_jobs(tools: Tools, queue: JobQueue) -> None:
    """Runs until cancelled."""
    while True:
        try:
            job = await queue.claim()
            if job:
                await run_job(tools, job)
                continue
        except (SQLAlchemyError, OSError, TimeoutError, LeaseLostError) as exc:
            # The job, if there was one, is picked up again when its lease runs out.
            logger.warning("queue not reachable", extra={"error_type": type(exc).__name__})
        await asyncio.sleep(POLL_EVERY_SECONDS)
