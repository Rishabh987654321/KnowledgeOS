from fastapi import APIRouter

from app.core.dependencies import Sessions, Settings
from app.schemas.contact import ContactCreate
from app.services import contact

router = APIRouter(tags=["contact"])


@router.post("/contact", status_code=204)
async def send_message(sessions: Sessions, settings: Settings, body: ContactCreate) -> None:
    """Needs no account."""
    await contact.send(sessions, settings, body)
