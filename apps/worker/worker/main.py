"""Worker process. Phase 1 only starts, checks its database and stops cleanly.

Claiming and running jobs arrives in phase 4.
"""

import asyncio
import logging
import signal

from knowledgeos_common.logging import configure_logging
from knowledgeos_common.settings import ConfigError, exit_config_error, load_settings
from knowledgeos_db import create_engine, ping
from sqlalchemy.exc import SQLAlchemyError

from worker.config import WorkerSettings

logger = logging.getLogger("worker")


async def run(settings: WorkerSettings, stop: asyncio.Event) -> None:
    engine = create_engine(settings.worker_database_url.get_secret_value(), pool_size=2)
    try:
        await ping(engine)
        logger.info("worker started")
        await stop.wait()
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
