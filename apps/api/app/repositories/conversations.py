"""Conversations are private to their author. RLS enforces it, and every query filters too."""

from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from uuid import UUID

from knowledgeos_db.models import (
    AnswerFeedback,
    Chunk,
    Collection,
    Conversation,
    Document,
    DocumentVersion,
    Message,
    MessageCitation,
    ParentSection,
)
from sqlalchemy import Row, and_, delete, func, or_, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageRequest
from app.repositories.collections import readable

LONGEST_ANSWER_SECONDS = 180
LEFT_BEHIND = timedelta(seconds=LONGEST_ANSWER_SECONDS + 20)

type AnyRow = Row[*tuple[Any, ...]]


def _mine(tenant_id: UUID, user_id: UUID) -> Any:
    return and_(Conversation.tenant_id == tenant_id, Conversation.user_id == user_id)


async def create(session: AsyncSession, tenant_id: UUID, user_id: UUID) -> Conversation:
    conversation = Conversation(tenant_id=tenant_id, user_id=user_id)
    session.add(conversation)
    await session.flush()
    await session.refresh(conversation)
    return conversation


async def list_mine(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, page: PageRequest, search: str | None
) -> list[Conversation]:
    """Last used first. One without a question yet has no title and isn't listed."""
    query = (
        select(Conversation)
        .where(_mine(tenant_id, user_id), Conversation.title.is_not(None))
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .limit(page.limit + 1)
    )
    if search:
        said = select(Message.conversation_id).where(
            Message.tenant_id == tenant_id,
            Message.conversation_id == Conversation.id,
            Message.content.icontains(search, autoescape=True),
        )
        found = Conversation.title.icontains(search, autoescape=True)
        query = query.where(or_(found, said.exists()))
    if page.after:
        query = query.where(tuple_(Conversation.updated_at, Conversation.id) < page.after)
    return list(await session.scalars(query))


async def get(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, conversation_id: UUID, *, lock: bool
) -> Conversation | None:
    query = select(Conversation).where(
        _mine(tenant_id, user_id), Conversation.id == conversation_id
    )
    found: Conversation | None = await session.scalar(query.with_for_update() if lock else query)
    return found


async def remove(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, conversation_id: UUID
) -> None:
    await session.execute(
        delete(Conversation).where(_mine(tenant_id, user_id), Conversation.id == conversation_id)
    )


async def list_messages(
    session: AsyncSession, tenant_id: UUID, conversation_id: UUID, page: PageRequest
) -> list[Message]:
    """Newest first, so a long conversation opens at its end."""
    query = (
        select(Message)
        .where(Message.tenant_id == tenant_id, Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(page.limit + 1)
    )
    if page.after:
        query = query.where(tuple_(Message.created_at, Message.id) < page.after)
    return list(await session.scalars(query))


async def find_question(
    session: AsyncSession, tenant_id: UUID, conversation_id: UUID, client_message_id: UUID
) -> Message | None:
    found: Message | None = await session.scalar(
        select(Message).where(
            Message.tenant_id == tenant_id,
            Message.conversation_id == conversation_id,
            Message.client_message_id == client_message_id,
        )
    )
    return found


async def find_answer(session: AsyncSession, tenant_id: UUID, question_id: UUID) -> Message | None:
    found: Message | None = await session.scalar(
        select(Message).where(Message.tenant_id == tenant_id, Message.reply_to == question_id)
    )
    return found


async def is_answering(session: AsyncSession, tenant_id: UUID, conversation_id: UUID) -> bool:
    """An answer that takes longer than any can was left behind by a crash."""
    found = await session.scalar(
        select(Message.id)
        .where(
            Message.tenant_id == tenant_id,
            Message.conversation_id == conversation_id,
            Message.status == "streaming",
            Message.updated_at > func.now() - LEFT_BEHIND,
        )
        .limit(1)
    )
    return found is not None


async def add_question(
    session: AsyncSession,
    tenant_id: UUID,
    conversation_id: UUID,
    client_message_id: UUID,
    content: str,
) -> tuple[UUID, UUID]:
    """The question and its empty answer. Returns the ID of each."""
    question = Message(
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        role="user",
        content=content,
        status="complete",
        client_message_id=client_message_id,
    )
    session.add(question)
    await session.flush()
    answer = Message(
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        role="assistant",
        status="streaming",
        reply_to=question.id,
        # Both get the transaction's time. This keeps the answer after its question.
        created_at=text("now() + interval '1 microsecond'"),
    )
    session.add(answer)
    await session.flush()
    return question.id, answer.id


async def restart_answer(session: AsyncSession, tenant_id: UUID, answer_id: UUID) -> None:
    await session.execute(
        delete(MessageCitation).where(
            MessageCitation.tenant_id == tenant_id, MessageCitation.message_id == answer_id
        )
    )
    await session.execute(
        update(Message)
        .where(Message.tenant_id == tenant_id, Message.id == answer_id)
        .values(
            content="",
            status="streaming",
            citation_status=None,
            error_code=None,
            model=None,
            updated_at=func.now(),
        )
    )


async def finish_answer(
    session: AsyncSession,
    tenant_id: UUID,
    answer_id: UUID,
    citations: Sequence[MessageCitation],
    **values: Any,
) -> bool:
    """False when the conversation was deleted while the answer was being written."""
    found = await session.scalar(
        update(Message)
        .where(Message.tenant_id == tenant_id, Message.id == answer_id)
        .values(**values, updated_at=func.now())
        .returning(Message.conversation_id)
    )
    if found is None:
        return False
    # Shared locks: a document can't be deleted between this check and saving. Its delete job
    # clears old citations, and would miss one that is saved after it ran.
    cited = {citation.document_id for citation in citations}
    live = set(
        await session.scalars(
            _live_documents(tenant_id)
            .where(Document.id.in_(cited))
            .order_by(Document.id)
            .with_for_update(read=True)
        )
    )
    for citation in citations:
        if citation.document_id not in live:
            citation.document_title = ""
            citation.heading = citation.snippet = citation.page_start = citation.page_end = None
    session.add_all(citations)
    await touch(session, tenant_id, found)
    return True


async def touch(session: AsyncSession, tenant_id: UUID, conversation_id: UUID) -> None:
    await session.execute(
        update(Conversation)
        .where(Conversation.tenant_id == tenant_id, Conversation.id == conversation_id)
        .values(updated_at=func.now())
    )


async def earlier_questions(
    session: AsyncSession, tenant_id: UUID, conversation_id: UUID, before: UUID, limit: int
) -> list[str]:
    """Oldest first. Only the person's own words, never old answers: those can hold facts from a
    document this person may no longer read."""
    moment = select(Message.created_at).where(Message.id == before).scalar_subquery()
    found = await session.scalars(
        select(Message.content)
        .where(
            Message.tenant_id == tenant_id,
            Message.conversation_id == conversation_id,
            Message.role == "user",
            Message.created_at < moment,
        )
        .order_by(Message.created_at.desc())
        .limit(limit)
    )
    return list(found)[::-1]


async def has_finished_answer(
    session: AsyncSession, tenant_id: UUID, conversation_id: UUID, message_id: UUID
) -> bool:
    found = await session.scalar(
        select(Message.id).where(
            Message.tenant_id == tenant_id,
            Message.conversation_id == conversation_id,
            Message.id == message_id,
            Message.role == "assistant",
            Message.status == "complete",
        )
    )
    return found is not None


async def rate(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, message_id: UUID, value: str | None
) -> None:
    if value is None:
        await session.execute(
            delete(AnswerFeedback).where(
                AnswerFeedback.tenant_id == tenant_id,
                AnswerFeedback.message_id == message_id,
                AnswerFeedback.user_id == user_id,
            )
        )
        return
    await session.execute(
        insert(AnswerFeedback)
        .values(tenant_id=tenant_id, message_id=message_id, user_id=user_id, value=value)
        .on_conflict_do_update(
            index_elements=[AnswerFeedback.tenant_id, AnswerFeedback.message_id],
            set_={"value": value},
        )
    )


async def ratings(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, message_ids: Sequence[UUID]
) -> dict[UUID, str]:
    rows = await session.execute(
        select(AnswerFeedback.message_id, AnswerFeedback.value).where(
            AnswerFeedback.tenant_id == tenant_id,
            AnswerFeedback.user_id == user_id,
            AnswerFeedback.message_id.in_(message_ids),
        )
    )
    return {message_id: value for message_id, value in rows}


async def has_asked(session: AsyncSession, tenant_id: UUID, user_id: UUID) -> bool:
    found = await session.scalar(
        select(Conversation.id)
        .where(_mine(tenant_id, user_id), Conversation.title.is_not(None))
        .limit(1)
    )
    return found is not None


def _readable_documents(tenant_id: UUID, user_id: UUID) -> Any:
    return (
        select(Document.id)
        .join(
            Collection,
            (Collection.tenant_id == Document.tenant_id)
            & (Collection.id == Document.collection_id),
        )
        .where(Document.tenant_id == tenant_id, Document.deleted_at.is_(None), readable(user_id))
    )


def _live_documents(tenant_id: UUID) -> Any:
    return select(Document.id).where(Document.tenant_id == tenant_id, Document.deleted_at.is_(None))


async def citations(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, message_ids: Sequence[UUID]
) -> Sequence[AnyRow]:
    """Each with `available`: whether this person may read the document today, and `deleted`."""
    allowed = _readable_documents(tenant_id, user_id)
    rows: Sequence[AnyRow] = (
        await session.execute(
            select(
                MessageCitation,
                MessageCitation.document_id.in_(allowed).label("available"),
                MessageCitation.document_id.not_in(_live_documents(tenant_id)).label("deleted"),
            )
            .where(
                MessageCitation.tenant_id == tenant_id, MessageCitation.message_id.in_(message_ids)
            )
            # S2 before S10
            .order_by(func.length(MessageCitation.source_label), MessageCitation.source_label)
        )
    ).all()
    return rows


async def open_source(
    session: AsyncSession,
    tenant_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
    message_id: UUID,
    label: str,
) -> AnyRow | None:
    """A citation with its section, only while this person may read the document."""
    row: AnyRow | None = (
        await session.execute(
            select(
                MessageCitation,
                Chunk.content.label("passage"),
                ParentSection.content.label("section"),
                (Document.current_version_id == MessageCitation.version_id).label("is_current"),
            )
            .join(
                Message,
                (Message.tenant_id == MessageCitation.tenant_id)
                & (Message.id == MessageCitation.message_id),
            )
            .join(
                Document,
                (Document.tenant_id == MessageCitation.tenant_id)
                & (Document.id == MessageCitation.document_id),
            )
            # The version must still exist, but its chunks may have been replaced since.
            .join(
                DocumentVersion,
                (DocumentVersion.tenant_id == MessageCitation.tenant_id)
                & (DocumentVersion.id == MessageCitation.version_id),
            )
            .outerjoin(
                Chunk,
                (Chunk.tenant_id == MessageCitation.tenant_id)
                & (Chunk.version_id == MessageCitation.version_id)
                & (Chunk.id == MessageCitation.chunk_id),
            )
            .outerjoin(
                ParentSection,
                (ParentSection.tenant_id == Chunk.tenant_id)
                & (ParentSection.id == Chunk.parent_section_id),
            )
            .where(
                MessageCitation.tenant_id == tenant_id,
                MessageCitation.message_id == message_id,
                MessageCitation.source_label == label,
                Message.conversation_id == conversation_id,
                MessageCitation.document_id.in_(_readable_documents(tenant_id, user_id)),
            )
        )
    ).one_or_none()
    return row
