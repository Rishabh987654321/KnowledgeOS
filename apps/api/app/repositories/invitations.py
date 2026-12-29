from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from knowledgeos_db.models import Invitation
from sqlalchemy import delete, func, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageRequest


async def create(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    email: str,
    role: str,
    token_hash: str,
    invited_by: UUID,
    expires_at: datetime,
) -> Invitation:
    invitation = Invitation(
        tenant_id=tenant_id,
        email=email,
        role=role,
        token_hash=token_hash,
        invited_by=invited_by,
        expires_at=expires_at,
    )
    session.add(invitation)
    await session.flush()
    await session.refresh(invitation)
    return invitation


async def list_pending(
    session: AsyncSession, tenant_id: UUID, page: PageRequest
) -> Sequence[Invitation]:
    query = (
        select(Invitation)
        .where(Invitation.tenant_id == tenant_id, Invitation.accepted_at.is_(None))
        .order_by(Invitation.created_at, Invitation.id)
        .limit(page.limit + 1)
    )
    if page.after:
        query = query.where(tuple_(Invitation.created_at, Invitation.id) > page.after)
    return (await session.scalars(query)).all()


async def delete_pending(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    invitation_id: UUID | None = None,
    email: str | None = None,
) -> list[UUID]:
    query = delete(Invitation).where(
        Invitation.tenant_id == tenant_id, Invitation.accepted_at.is_(None)
    )
    if invitation_id:
        query = query.where(Invitation.id == invitation_id)
    if email:
        query = query.where(Invitation.email == email)
    return list(await session.scalars(query.returning(Invitation.id)))


async def find_usable(
    session: AsyncSession, token_hash: str, *, for_update: bool = False
) -> Invitation | None:
    """Policy invitation_by_token shows only the invitation whose token the caller holds."""
    await session.execute(
        text("SELECT set_config('app.invite_token_hash', :hash, true)"), {"hash": token_hash}
    )
    query = select(Invitation).where(
        Invitation.token_hash == token_hash,
        Invitation.accepted_at.is_(None),
        Invitation.expires_at > func.now(),
    )
    if for_update:
        query = query.with_for_update()
    return await session.scalar(query)
