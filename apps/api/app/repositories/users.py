from datetime import UTC, datetime
from uuid import UUID

from knowledgeos_db.models import User
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

LONG_AGO = datetime(1970, 1, 1, tzinfo=UTC)


async def find_or_create(
    session: AsyncSession, subject: str, email: str, issued_at: datetime | None
) -> UUID | None:
    """None for a token from before the account was deleted: another open tab must not bring the
    email address back. A later login can only happen if the login itself was not deleted, and then
    it starts again with an empty account."""
    row = (
        await session.execute(
            select(User.id, User.email, User.deleted_at).where(User.auth_subject == subject)
        )
    ).one_or_none()
    if row and row.email == email and row.deleted_at is None:
        user_id: UUID = row.id
        return user_id
    statement = insert(User).values(auth_subject=subject, email=email)
    # Handles two first requests at once, and an email changed at the auth provider.
    result = await session.execute(
        statement.on_conflict_do_update(
            index_elements=[User.auth_subject],
            set_={"email": statement.excluded.email, "deleted_at": None},
            where=or_(User.deleted_at.is_(None), User.deleted_at < (issued_at or LONG_AGO)),
        ).returning(User.id)
    )
    return result.scalar_one_or_none()
