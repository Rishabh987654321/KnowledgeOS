"""How often one person may do things that create rows, files or work.

Questions have their own daily limits, in answering.py.
"""

from datetime import timedelta
from enum import StrEnum
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import ApiSettings
from app.core.errors import ApiError
from app.repositories import rate_limits

HOUR, DAY = timedelta(hours=1), timedelta(days=1)


class Action(StrEnum):
    organization = "organization"
    invitation = "invitation"
    collection = "collection"
    upload = "upload"
    retry = "retry"
    conversation = "conversation"


async def spend(
    session: AsyncSession, user_id: UUID, settings: ApiSettings, action: Action
) -> None:
    """Call it in the transaction that does the work, so only what succeeds is counted."""
    limit, window, what = {
        Action.organization: (settings.max_organizations_per_user_day, DAY, "organizations"),
        Action.invitation: (settings.max_invitations_per_user_hour, HOUR, "invitations"),
        Action.collection: (settings.max_collections_per_user_hour, HOUR, "collections"),
        Action.upload: (settings.max_uploads_per_user_hour, HOUR, "uploads"),
        Action.retry: (settings.max_retries_per_user_hour, HOUR, "retries and reindexing"),
        Action.conversation: (settings.max_conversations_per_user_hour, HOUR, "new chats"),
    }[action]
    used, seconds = await rate_limits.count(session, user_id, action, window)
    if used > limit:
        minutes = max(1, round(seconds / 60))
        wait = f"{minutes} minute{'s' if minutes > 1 else ''}"
        if minutes >= 90:
            wait = f"{round(minutes / 60)} hours"
        raise ApiError(
            429,
            "rate_limited",
            f"That's a lot of {what} in a short time. Try again in {wait}",
            details={"limit": limit},
            headers={"Retry-After": str(seconds)},
        )
