from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

SessionFactory = async_sessionmaker[AsyncSession]


def create_session_factory(engine: AsyncEngine) -> SessionFactory:
    return async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def tenant_session(
    factory: SessionFactory,
    *,
    user_id: UUID | None = None,
    tenant_id: UUID | None = None,
) -> AsyncIterator[AsyncSession]:
    """One transaction with the RLS context set. Commits on success, rolls back on error.

    `set_config(..., true)` is local to the transaction, so a pooled connection carries
    nothing over to its next user. IDs must come from the verified token and a membership
    lookup. Don't hold this open during an LLM, embedding or storage call.
    """
    async with factory() as session, session.begin():
        await set_context(session, user_id=user_id, tenant_id=tenant_id)
        yield session


async def set_context(
    session: AsyncSession, *, user_id: UUID | None = None, tenant_id: UUID | None = None
) -> None:
    await session.execute(
        text(
            "SELECT set_config('app.user_id', :user_id, true),"
            " set_config('app.tenant_id', :tenant_id, true)"
        ),
        {
            "user_id": str(user_id) if user_id else "",
            "tenant_id": str(tenant_id) if tenant_id else "",
        },
    )
