from datetime import timedelta
from uuid import UUID

from knowledgeos_db.models import RateLimit
from sqlalchemy import case, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession


async def count(
    session: AsyncSession, user_id: UUID, action: str, window: timedelta
) -> tuple[int, int]:
    """Adds one. Returns how many there are in this window, and the seconds until it ends.

    The row stays locked until the transaction ends, so simultaneous requests are counted one by
    one. If the transaction fails, nothing was counted.
    """
    over = RateLimit.window_start <= func.now() - window
    row = (
        await session.execute(
            insert(RateLimit)
            .values(user_id=user_id, action=action)
            .on_conflict_do_update(
                index_elements=[RateLimit.user_id, RateLimit.action],
                set_={
                    "count": case((over, 1), else_=RateLimit.count + 1),
                    "window_start": case((over, func.now()), else_=RateLimit.window_start),
                },
            )
            .returning(
                RateLimit.count,
                func.ceil(func.extract("epoch", RateLimit.window_start + window - func.now())),
            )
        )
    ).one()
    # The window can start a moment after this transaction did, if another one opened it.
    return row[0], min(max(1, int(row[1])), int(window.total_seconds()))
