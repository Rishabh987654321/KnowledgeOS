"""Worker process. For now it only clears abandoned uploads; running jobs arrives in phase 4."""

import asyncio
import logging
import signal
from contextlib import suppress

from knowledgeos_common.logging import configure_logging
from knowledgeos_common.settings import ConfigError, exit_config_error, load_settings
from knowledgeos_common.storage import StorageError, open_storage
from knowledgeos_db import create_engine, create_session_factory, ping
from knowledgeos_db.session import SessionFactory
from sqlalchemy.exc import SQLAlchemyError

from worker.cleanup import remove_abandoned_uploads
from worker.config import WorkerSettings

logger = logging.getLogger("worker")

SWEEP_EVERY_SECONDS = 600


async def sweep_until(
    stop: asyncio.Event, sessions: SessionFactory, settings: WorkerSettings
) -> None:
    async with open_storage(settings) as storage:
        while not stop.is_set():
            try:
                await remove_abandoned_uploads(sessions, storage)
            except (StorageError, SQLAlchemyError, OSError, TimeoutError) as exc:
                # Nothing is lost: the next sweep finds the same uploads.
                logger.warning("cleanup failed", extra={"error_type": type(exc).__name__})
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), SWEEP_EVERY_SECONDS)


async def run(settings: WorkerSettings, stop: asyncio.Event) -> None:
    engine = create_engine(settings.worker_database_url.get_secret_value(), pool_size=2)
    try:
        await ping(engine)
        logger.info("worker started")
        await sweep_until(stop, create_session_factory(engine), settings)
        logger.info("worker stopped")
    finally:
        await engine.dispose()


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
    try:
        asyncio.run(serve(settings))
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.error("database not reachable", extra={"error_type": type(exc).__name__})
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
