from knowledgeos_db.session import SessionFactory

from app.core.config import ApiSettings
from app.core.errors import ApiError
from app.repositories import contact
from app.schemas.contact import ContactCreate


async def send(sessions: SessionFactory, settings: ApiSettings, body: ContactCreate) -> None:
    if body.website:
        return  # a program filled in the hidden field: don't tell it that this gave it away
    async with sessions() as session, session.begin():
        saved = await contact.add(
            session,
            name=body.name,
            email=body.email,
            topic=body.topic,
            message=body.message,
            per_address_day=settings.max_contact_messages_per_address_day,
            per_hour=settings.max_contact_messages_per_hour,
        )
    if not saved:
        # Doesn't say which limit it was: that would tell whether an address has written before.
        raise ApiError(
            429,
            "rate_limited",
            "We can't take more messages right now. Try again later, or write us an email",
            headers={"Retry-After": "3600"},
        )
