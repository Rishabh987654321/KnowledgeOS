"""Counts what was used. Days start at 00:00 UTC."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from knowledgeos_db.models import ProviderDailyUsage, UsageEvent
from knowledgeos_db.usage import TODAY, add_provider_usage
from sqlalchemy import Date, cast, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

APP_CHATS = {"provider": "app", "model": "chat"}  # the row that counts questions app-wide


@dataclass(frozen=True)
class Spent:
    kind: Literal["chat", "embedding", "rerank"]
    provider: str
    model: str
    input_tokens: int
    output_tokens: int = 0


async def count_chat(session: AsyncSession) -> int:
    """Adds one and returns today's total for the whole app.

    The row stays locked until the transaction ends. Every other question waits here, so whatever
    is counted next in this transaction can't change underneath it.
    """
    return await add_provider_usage(session, APP_CHATS["provider"], APP_CHATS["model"])


async def chats_today(session: AsyncSession, tenant_id: UUID, user_id: UUID) -> tuple[int, int]:
    """This person's, and the whole organization's."""
    row = (
        await session.execute(
            select(
                func.count().filter(UsageEvent.user_id == user_id),
                func.count(),
            ).where(
                UsageEvent.tenant_id == tenant_id,
                UsageEvent.kind == "chat",
                cast(func.timezone("UTC", UsageEvent.created_at), Date) == TODAY,
            )
        )
    ).one()
    return row[0], row[1]


async def chats_today_everywhere(session: AsyncSession) -> int:
    """Only looks. `count_chat` is the one that decides."""
    found = await session.scalar(
        select(ProviderDailyUsage.requests).where(
            ProviderDailyUsage.provider == APP_CHATS["provider"],
            ProviderDailyUsage.model == APP_CHATS["model"],
            ProviderDailyUsage.day == TODAY,
        )
    )
    return found or 0


async def add_chat(session: AsyncSession, tenant_id: UUID, user_id: UUID) -> UUID:
    chat_id: UUID | None = await session.scalar(
        insert(UsageEvent)
        .values(tenant_id=tenant_id, user_id=user_id, kind="chat", provider="none", model="none")
        .returning(UsageEvent.id)
    )
    assert chat_id  # noqa: S101
    return chat_id


async def give_back_chat(session: AsyncSession, tenant_id: UUID, chat_id: UUID) -> None:
    """The question got no answer through no fault of the person who asked."""
    gone = await session.scalar(
        delete(UsageEvent)
        .where(UsageEvent.tenant_id == tenant_id, UsageEvent.id == chat_id)
        .returning(cast(func.timezone("UTC", UsageEvent.created_at), Date))
    )
    if gone:
        await session.execute(
            update(ProviderDailyUsage)
            .where(
                ProviderDailyUsage.provider == APP_CHATS["provider"],
                ProviderDailyUsage.model == APP_CHATS["model"],
                ProviderDailyUsage.day == gone,
                ProviderDailyUsage.requests > 0,
            )
            .values(requests=ProviderDailyUsage.requests - 1)
        )


async def record(
    session: AsyncSession,
    tenant_id: UUID,
    user_id: UUID | None,
    chat_id: UUID,
    spent: Iterable[Spent],
) -> None:
    for item in spent:
        await add_provider_usage(
            session, item.provider, item.model, tokens=item.input_tokens + item.output_tokens
        )
        values: dict[str, Any] = {
            "provider": item.provider,
            "model": item.model,
            "input_tokens": item.input_tokens,
            "output_tokens": item.output_tokens,
        }
        if item.kind == "chat":
            # The question was already counted when it was accepted.
            await session.execute(
                update(UsageEvent)
                .where(UsageEvent.tenant_id == tenant_id, UsageEvent.id == chat_id)
                .values(
                    values
                    | {
                        "input_tokens": UsageEvent.input_tokens + item.input_tokens,
                        "output_tokens": UsageEvent.output_tokens + item.output_tokens,
                    }
                )
            )
        else:
            await session.execute(
                insert(UsageEvent).values(
                    tenant_id=tenant_id, user_id=user_id, kind=item.kind, **values
                )
            )
