"""App-wide counters for the free allowances. Days start at 00:00 UTC."""

from sqlalchemy import Date, cast, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from knowledgeos_db.models import ProviderDailyUsage

TODAY = cast(func.timezone("UTC", func.now()), Date)


async def add_provider_usage(
    session: AsyncSession, provider: str, model: str, *, tokens: int = 0
) -> int:
    """Counts one request and returns today's number. The row stays locked until the transaction
    ends."""
    total = await session.scalar(
        insert(ProviderDailyUsage)
        .values(provider=provider, model=model, day=TODAY, requests=1, tokens=tokens)
        .on_conflict_do_update(
            index_elements=["provider", "model", "day"],
            set_={
                "requests": ProviderDailyUsage.requests + 1,
                "tokens": ProviderDailyUsage.tokens + tokens,
            },
        )
        .returning(ProviderDailyUsage.requests)
    )
    return total or 0
