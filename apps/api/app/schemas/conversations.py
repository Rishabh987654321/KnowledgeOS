from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Rating = Literal["helpful", "not_helpful"]
CitationStatus = Literal["verified", "unverified", "insufficient_evidence"]


class ConversationOut(BaseModel):
    id: UUID
    title: str | None = Field(description="Empty until the first question.")
    created_at: datetime
    updated_at: datetime


class ConversationUpdate(BaseModel):
    title: Title


class CitationOut(BaseModel):
    """Without access to the document, only the label and whether it was deleted are sent."""

    source_id: str
    available: bool
    deleted: bool = Field(default=False, description="Nobody can open it any more.")
    document_id: UUID | None = None
    document_title: str | None = None
    heading: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    snippet: str | None = None


class MessageOut(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
    status: Literal["streaming", "complete", "cancelled", "failed"]
    citation_status: CitationStatus | None
    error_code: str | None = Field(
        description="Why it failed. `answer_cut_short` marks a complete answer at its length limit."
    )
    client_message_id: UUID | None
    reply_to: UUID | None
    created_at: datetime
    citations: list[CitationOut]
    feedback: Rating | None = None


class Feedback(BaseModel):
    value: Rating | None = Field(description="Null takes the rating back.")


class QuestionsLeft(BaseModel):
    left: int = Field(description="For you, now. Never more than your organization has left.")
    limit: int = Field(description="Per person and day.")
    resets_at: datetime


class Suggestion(BaseModel):
    question: str


class Question(BaseModel):
    client_message_id: UUID = Field(description="Send the same one again to retry safely.")
    message: str = Field(max_length=10_000)
    collection_ids: list[UUID] | None = Field(default=None, max_length=100)


class SourceOut(BaseModel):
    """The cited passage inside its section, for the source panel."""

    source_id: str
    document_id: UUID
    version_id: UUID
    document_title: str
    heading: str | None
    page_start: int | None
    page_end: int | None
    before: str
    passage: str
    after: str
    is_current: bool = Field(description="False when a newer version has replaced this one.")
