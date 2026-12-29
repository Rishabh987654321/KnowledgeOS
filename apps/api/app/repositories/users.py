from uuid import UUID

from knowledgeos_db.models import User
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession


async def find_or_create(session: AsyncSession, subject: str, email: str) -> UUID:
    row = (
        await session.execute(select(User.id, User.email).where(User.auth_subject == subject))
    ).one_or_none()
    if row and row.email == email:
        user_id: UUID = row.id
        return user_id
    statement = insert(User).values(auth_subject=subject, email=email)
    # Handles two first requests at once, and an email changed at the auth provider.
    result = await session.execute(
        statement.on_conflict_do_update(
            index_elements=[User.auth_subject], set_={"email": statement.excluded.email}
        ).returning(User.id)
    )
    return result.scalar_one()
