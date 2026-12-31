from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def add(
    session: AsyncSession,
    *,
    name: str,
    email: str,
    topic: str,
    message: str,
    per_address_day: int,
    per_hour: int,
) -> bool:
    """False if a limit is reached. The app has no other right to these messages."""
    saved: bool = (
        await session.execute(
            text(
                "SELECT add_contact_message(:name, :email, :topic, :message,"
                " :per_address_day, :per_hour)"
            ),
            {
                "name": name,
                "email": email,
                "topic": topic,
                "message": message,
                "per_address_day": per_address_day,
                "per_hour": per_hour,
            },
        )
    ).scalar_one()
    return saved
