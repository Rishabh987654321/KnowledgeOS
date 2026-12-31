from uuid import UUID

from knowledgeos_db.models import Conversation, Message, MessageCitation

from app.core.config import ApiSettings
from app.core.dependencies import Workspace
from app.core.errors import ApiError
from app.core.pagination import Page, PageRequest, to_page
from app.repositories import conversations
from app.schemas.conversations import CitationOut, ConversationOut, MessageOut, Rating, SourceOut
from app.services.limits import Action, spend


async def find(workspace: Workspace, conversation_id: UUID, *, lock: bool = False) -> Conversation:
    """Someone else's conversation looks the same as none at all."""
    found = await conversations.get(
        workspace.session, workspace.tenant_id, workspace.user.id, conversation_id, lock=lock
    )
    if found is None:
        raise ApiError(404, "conversation_not_found", "Conversation not found")
    return found


async def create(workspace: Workspace, settings: ApiSettings) -> ConversationOut:
    await spend(workspace.session, workspace.user.id, settings, Action.conversation)
    created = await conversations.create(workspace.session, workspace.tenant_id, workspace.user.id)
    return ConversationOut.model_validate(created, from_attributes=True)


async def list_mine(
    workspace: Workspace, page: PageRequest, search: str | None
) -> Page[ConversationOut]:
    rows = await conversations.list_mine(
        workspace.session, workspace.tenant_id, workspace.user.id, page, (search or "").strip()
    )
    return to_page(rows, page, item=ConversationOut, key=("updated_at", "id"))


async def get(workspace: Workspace, conversation_id: UUID) -> ConversationOut:
    found = await find(workspace, conversation_id)
    return ConversationOut.model_validate(found, from_attributes=True)


async def rename(workspace: Workspace, conversation_id: UUID, title: str) -> ConversationOut:
    found = await find(workspace, conversation_id, lock=True)
    found.title = title
    await workspace.session.flush()
    return ConversationOut.model_validate(found, from_attributes=True)


async def remove(workspace: Workspace, conversation_id: UUID) -> None:
    await find(workspace, conversation_id)
    await conversations.remove(
        workspace.session, workspace.tenant_id, workspace.user.id, conversation_id
    )


async def messages(
    workspace: Workspace, conversation_id: UUID, page: PageRequest
) -> Page[MessageOut]:
    await find(workspace, conversation_id)
    rows = await conversations.list_messages(
        workspace.session, workspace.tenant_id, conversation_id, page
    )
    cited = await conversations.citations(
        workspace.session, workspace.tenant_id, workspace.user.id, [row.id for row in rows]
    )
    rated = await conversations.ratings(
        workspace.session, workspace.tenant_id, workspace.user.id, [row.id for row in rows]
    )
    answering = await conversations.is_answering(
        workspace.session, workspace.tenant_id, conversation_id
    )
    items = [
        message_out(
            row,
            [citation_out(*found) for found in cited if found[0].message_id == row.id],
            lost=row.status == "streaming" and not answering,
        ).model_copy(update={"feedback": rated.get(row.id)})
        for row in rows
    ]
    return to_page(items, page, item=MessageOut, key=("created_at", "id"))


async def rate(
    workspace: Workspace, conversation_id: UUID, message_id: UUID, value: Rating | None
) -> None:
    await find(workspace, conversation_id)
    session, tenant_id = workspace.session, workspace.tenant_id
    if not await conversations.has_finished_answer(session, tenant_id, conversation_id, message_id):
        raise ApiError(404, "answer_not_found", "Answer not found")
    await conversations.rate(session, tenant_id, workspace.user.id, message_id, value)


def message_out(message: Message, cited: list[CitationOut], *, lost: bool = False) -> MessageOut:
    return MessageOut(
        id=message.id,
        role="user" if message.role == "user" else "assistant",
        content=message.content,
        status="failed" if lost else message.status,  # type: ignore[arg-type]
        citation_status=message.citation_status,  # type: ignore[arg-type]
        error_code="interrupted" if lost else message.error_code,
        client_message_id=message.client_message_id,
        reply_to=message.reply_to,
        created_at=message.created_at,
        citations=cited,
    )


def citation_out(citation: MessageCitation, available: bool, deleted: bool) -> CitationOut:
    if not available:
        return CitationOut(source_id=citation.source_label, available=False, deleted=deleted)
    return CitationOut(
        source_id=citation.source_label,
        available=True,
        document_id=citation.document_id,
        document_title=citation.document_title,
        heading=citation.heading,
        page_start=citation.page_start,
        page_end=citation.page_end,
        snippet=citation.snippet,
    )


async def source(
    workspace: Workspace, conversation_id: UUID, message_id: UUID, label: str
) -> SourceOut:
    await find(workspace, conversation_id)
    row = await conversations.open_source(
        workspace.session,
        workspace.tenant_id,
        workspace.user.id,
        conversation_id,
        message_id,
        label,
    )
    if row is None:
        raise ApiError(404, "source_not_available", "This source is no longer available to you")
    citation: MessageCitation = row[0]
    before, passage, after = place(row.section, row.passage or citation.snippet or "")
    return SourceOut(
        source_id=citation.source_label,
        document_id=citation.document_id,
        version_id=citation.version_id,
        document_title=citation.document_title,
        heading=citation.heading,
        page_start=citation.page_start,
        page_end=citation.page_end,
        before=before,
        passage=passage,
        after=after,
        is_current=bool(row.is_current),
    )


def place(section: str | None, passage: str) -> tuple[str, str, str]:
    """Where the passage is in its section. A table part repeats the header row, so its first
    line may be found elsewhere: then the rest is looked for."""
    for part in (passage, passage.partition("\n")[2]):
        if section and part.strip() and (at := section.find(part)) >= 0:
            return section[:at], part, section[at + len(part) :]
    return "", passage, ""
