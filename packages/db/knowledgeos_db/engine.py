import asyncio
import ssl

from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

STATEMENT_SECONDS = 60  # far more than any of ours needs: only a frozen connection takes longer


LOCAL_HOSTS = {None, "localhost", "127.0.0.1", "::1"}


def _encryption(url: str) -> dict[str, ssl.SSLContext]:
    """A database elsewhere must prove who it is, unless its address says ssl=disable."""
    parsed = make_url(url)
    if parsed.host in LOCAL_HOSTS or parsed.query.get("ssl") == "disable":
        return {}
    return {"ssl": ssl.create_default_context()}


def create_engine(url: str, *, pool_size: int = 5) -> AsyncEngine:
    return create_async_engine(
        url,
        pool_size=pool_size,
        max_overflow=0,
        pool_pre_ping=True,
        # Keep SQL parameters, which can hold document text, out of exceptions and logs.
        hide_parameters=True,
        connect_args={"timeout": 5, "command_timeout": STATEMENT_SECONDS, **_encryption(url)},
    )


async def ping(engine: AsyncEngine, *, timeout_seconds: float = 3) -> None:
    """Raise if the database cannot answer in time."""
    async with asyncio.timeout(timeout_seconds), engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
