import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

STATEMENT_SECONDS = 60  # far more than any of ours needs: only a frozen connection takes longer


def create_engine(url: str, *, pool_size: int = 5) -> AsyncEngine:
    return create_async_engine(
        url,
        pool_size=pool_size,
        max_overflow=0,
        pool_pre_ping=True,
        # Keep SQL parameters, which can hold document text, out of exceptions and logs.
        hide_parameters=True,
        connect_args={"timeout": 5, "command_timeout": STATEMENT_SECONDS},
    )


async def ping(engine: AsyncEngine, *, timeout_seconds: float = 3) -> None:
    """Raise if the database cannot answer in time."""
    async with asyncio.timeout(timeout_seconds), engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
