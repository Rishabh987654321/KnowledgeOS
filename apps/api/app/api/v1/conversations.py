from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import StreamingResponse

from app.core.dependencies import Membership, Settings, User
from app.core.pagination import Page, Paging
from app.schemas.conversations import (
    ConversationOut,
    ConversationUpdate,
    Feedback,
    MessageOut,
    Question,
    SourceOut,
)
from app.services import chat, conversations
from app.services.chat import Chat

router = APIRouter(prefix="/orgs/{slug}/conversations", tags=["conversations"])


def chat_tools(request: Request) -> Chat:
    found: Chat = request.app.state.chat
    return found


@router.get("")
async def list_conversations(
    workspace: Membership,
    page: Paging,
    q: Annotated[str | None, Query(max_length=100, description="Searches names and text.")] = None,
) -> Page[ConversationOut]:
    return await conversations.list_mine(workspace, page, q)


@router.post("", status_code=201)
async def create_conversation(workspace: Membership, settings: Settings) -> ConversationOut:
    return await conversations.create(workspace, settings)


@router.get("/{conversation_id}")
async def get_conversation(workspace: Membership, conversation_id: UUID) -> ConversationOut:
    return await conversations.get(workspace, conversation_id)


@router.patch("/{conversation_id}")
async def rename_conversation(
    workspace: Membership, conversation_id: UUID, body: ConversationUpdate
) -> ConversationOut:
    return await conversations.rename(workspace, conversation_id, body.title)


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(workspace: Membership, conversation_id: UUID) -> None:
    await conversations.remove(workspace, conversation_id)


@router.get("/{conversation_id}/messages")
async def list_messages(
    workspace: Membership, conversation_id: UUID, page: Paging
) -> Page[MessageOut]:
    return await conversations.messages(workspace, conversation_id, page)


@router.get("/{conversation_id}/messages/{message_id}/sources/{source_id}")
async def get_source(
    workspace: Membership,
    conversation_id: UUID,
    message_id: UUID,
    source_id: Annotated[str, Path(pattern=r"^S\d{1,3}$")],
) -> SourceOut:
    return await conversations.source(workspace, conversation_id, message_id, source_id)


@router.put("/{conversation_id}/messages/{message_id}/feedback", status_code=204)
async def rate_answer(
    workspace: Membership, conversation_id: UUID, message_id: UUID, body: Feedback
) -> None:
    await conversations.rate(workspace, conversation_id, message_id, body.value)


# Opens its own short transactions: none may stay open while a model works.
@router.post(
    "/{conversation_id}/messages/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "See docs/Api.md"}},
)
async def ask_question(
    slug: str,
    conversation_id: UUID,
    user: User,
    tools: Annotated[Chat, Depends(chat_tools)],
    body: Question,
) -> StreamingResponse:
    events = await chat.stream(tools, slug, user, conversation_id, body)
    return StreamingResponse(events, media_type="text/event-stream")
