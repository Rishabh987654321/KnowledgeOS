"""Worker process: indexes uploaded documents and clears up what was left behind."""

import asyncio
import logging
import signal
from contextlib import suppress

from knowledgeos_common.logging import configure_logging
from knowledgeos_common.scanner import create_scanner
from knowledgeos_common.settings import ConfigError, exit_config_error, load_settings
from knowledgeos_common.storage import StorageError, open_storage
from knowledgeos_common.tracing import configure_tracing, stop_tracing
from knowledgeos_db import create_engine, create_session_factory, ping
from knowledgeos_rag.embeddings import (
    EmbeddingError,
    EmbeddingProvider,
    EmbeddingQuotaError,
    EmbeddingRefusedError,
    open_embeddings,
)
from knowledgeos_rag.tokens import count_tokens
from sqlalchemy.exc import SQLAlchemyError

from worker.cleanup import remove_abandoned_uploads
from worker.config import WorkerSettings
from worker.ingest import Tools
from worker.queue import LeaseLostError, PostgresJobQueue, bury_lost_jobs
from worker.reconcile import remove_orphaned_files, restart_deletes
from worker.runner import take_jobs

logger = logging.getLogger("worker")

UPLOAD_SWEEP_SECONDS = 600
LOST_JOB_SWEEP_SECONDS = 60
FILE_SWEEP_SECONDS = 6 * 3600
RESTART_SECONDS = 30


async def sweep(tools: Tools) -> None:
    """Runs until cancelled. Whatever goes wrong, the next round finds the same things again."""
    rounds = 0
    while True:
        try:
            await bury_lost_jobs(tools.sessions)
            await restart_deletes(tools.sessions)
            if rounds % (UPLOAD_SWEEP_SECONDS // LOST_JOB_SWEEP_SECONDS) == 0:
                await remove_abandoned_uploads(tools.sessions, tools.storage)
            if rounds % (FILE_SWEEP_SECONDS // LOST_JOB_SWEEP_SECONDS) == 0:
                await remove_orphaned_files(tools.sessions, tools.storage)
        except (StorageError, SQLAlchemyError, OSError, TimeoutError, LeaseLostError) as exc:
            logger.warning("cleanup failed", extra={"error_type": type(exc).__name__})
        rounds += 1
        await asyncio.sleep(LOST_JOB_SWEEP_SECONDS)


async def check_embeddings(embeddings: EmbeddingProvider) -> None:
    """Better to refuse to start than to fail every document because of a wrong token."""
    try:
        await embeddings.embed(["ready"])
    except EmbeddingRefusedError:
        raise ConfigError(
            "The embedding provider refused a test request: check CLOUDFLARE_ACCOUNT_ID and"
            " CLOUDFLARE_API_TOKEN"
        ) from None
    except EmbeddingQuotaError:
        logger.warning("today's embedding quota is used up")
    except EmbeddingError:
        logger.warning("embedding provider not reachable, will keep trying")


async def run(settings: WorkerSettings, stop: asyncio.Event) -> None:
    count_tokens(["ready"])  # loads the tokenizer now, not during the first job
    jobs = settings.max_concurrent_jobs
    engine = create_engine(settings.worker_database_url.get_secret_value(), pool_size=jobs + 2)
    try:
        await ping(engine)
        async with open_storage(settings) as storage, open_embeddings(settings) as embeddings:
            await check_embeddings(embeddings)
            sessions = create_session_factory(engine)
            tools = Tools(
                sessions,
                storage,
                embeddings,
                create_scanner(settings),
                parser_memory_bytes=settings.parser_memory_mb * 1024 * 1024,
                parser_timeout=settings.parser_timeout_seconds,
            )
            queue = PostgresJobQueue(sessions)
            logger.info("worker started")
            tasks = [asyncio.create_task(sweep(tools))]
            tasks += [asyncio.create_task(take_jobs(tools, queue)) for _ in range(jobs)]
            stopping = asyncio.create_task(stop.wait())
            try:
                done, _ = await asyncio.wait(
                    (stopping, *tasks), return_when=asyncio.FIRST_COMPLETED
                )
                for task in done - {stopping}:
                    task.result()  # none of them should end, so this raises why one did
            finally:
                for task in (stopping, *tasks):
                    task.cancel()
                with suppress(asyncio.CancelledError):
                    await asyncio.gather(stopping, *tasks, return_exceptions=True)
        logger.info("worker stopped")
    finally:
        await engine.dispose()


async def run_embedded(settings: WorkerSettings) -> None:
    """Inside the API, for the free demo. Trouble here must not take the API down with it, so it
    waits and starts again. Cancelling it hands unfinished jobs back."""
    while True:
        try:
            await run(settings, asyncio.Event())
        except Exception as exc:  # the text can hold addresses, so only its kind is logged
            logger.error("worker stopped", extra={"error_type": type(exc).__name__})
        await asyncio.sleep(RESTART_SECONDS)


async def serve(settings: WorkerSettings) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    await run(settings, stop)


def main() -> None:
    try:
        settings = load_settings(WorkerSettings)
    except ConfigError as exc:
        exit_config_error(exc)
    configure_logging(settings.log_level)
    configure_tracing("knowledgeos-worker", settings.traces_url)
    try:
        asyncio.run(serve(settings))
    except (ConfigError, FileNotFoundError) as exc:
        logger.error(str(exc))
        raise SystemExit(1) from None
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.error("database not reachable", extra={"error_type": type(exc).__name__})
        raise SystemExit(1) from None
    finally:
        stop_tracing()


if __name__ == "__main__":
    main()
