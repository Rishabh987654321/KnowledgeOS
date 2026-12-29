import logging

from knowledgeos_db import ping
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.errors import ApiError

logger = logging.getLogger("app.health")


async def check_ready(engine: AsyncEngine) -> None:
    try:
        await ping(engine)
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.warning("database not reachable", extra={"error_type": type(exc).__name__})
        raise ApiError(
            503, "not_ready", "The service is not ready yet", headers={"Retry-After": "5"}
        ) from exc
