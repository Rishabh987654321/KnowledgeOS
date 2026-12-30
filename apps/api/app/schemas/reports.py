from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

AuditArea = Literal["organization", "member", "ownership", "invitation", "collection", "document"]


class UsageDay(BaseModel):
    day: date
    questions: int
    answer_tokens: int = Field(description="Read and written by the answer model.")
    search_tokens: int = Field(description="Used to index documents and to search them.")


class UsageLimit(BaseModel):
    used: int
    limit: int


class UsageOut(BaseModel):
    """Days start at 00:00 UTC. Every day is listed, also those without any use."""

    days: list[UsageDay]
    questions_today: UsageLimit
    documents: UsageLimit
    questions_per_person: int
    stored_bytes: int


class AuditLogOut(BaseModel):
    id: UUID
    created_at: datetime
    actor_email: str | None
    action: str
    target_type: str | None
    target_id: UUID | None
    target_name: str | None = Field(
        description="Null when it is gone, or when you may not read the document."
    )
    details: dict[str, str]
