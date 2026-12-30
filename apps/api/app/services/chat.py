"""Asking in a conversation: saves the question, streams the answer, and saves how it ended.

The answer is written by a task of its own. When the reader leaves, the web server cancels the
response in a way that makes saving anything impossible, so the task is told to stop instead and
can still save what there is.
"""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Coroutine
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from knowledgeos_common.logging import request_id_var
from knowledgeos_db.models import MessageCitation
from knowledgeos_rag.citations import CheckedAnswer, check_partial
from knowledgeos_rag.context import Source

from app.core.dependencies import CurrentUser, Workspace, open_workspace
from app.core.errors import ApiError
from app.repositories import conversations
from app.repositories.conversations import LONGEST_ANSWER_SECONDS
from app.schemas.conversations import CitationOut, MessageOut, Question
from app.services import answering
from app.services.answering import Answer, Asker, Sources, Stage, Token
from app.services.conversations import citation_out, find, message_out

logger = logging.getLogger("app.chat")

KEEP_ALIVE_SECONDS = 15.0
EARLIER_QUESTIONS = 1  # with two, the model mixed up similar codes (docs/Rag.md)
TITLE_CHARS = 80


class RunningAnswers:
    """Keeps the tasks alive, and stops them cleanly when the server shuts down."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[Any]] = set()

    def start[T](self, work: Coroutine[Any, Any, T]) -> asyncio.Task[T]:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def stop(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        while self._tasks:  # stopping one can start another that saves it
            await asyncio.gather(*self._tasks, return_exceptions=True)


@dataclass(frozen=True)
class Chat:
    asker: Asker
    running: RunningAnswers


@dataclass
class _Started:
    answer_id: UUID
    question: str
    chat_id: UUID
    earlier: list[str]


@dataclass
class _Progress:
    text: str = ""
    sources: list[Source] = field(default_factory=list)


async def stream(
    chat: Chat, slug: str, user: CurrentUser, conversation_id: UUID, question: Question
) -> AsyncGenerator[str]:
    """Everything that can be refused is refused here, before the response starts."""
    text = answering.clean_question(question.message)
    async with open_workspace(slug, chat.asker.sessions, user) as workspace:
        started = await _start(workspace, chat.asker, conversation_id, question, text)
    if isinstance(started, MessageOut):
        return _replay(started)
    events: asyncio.Queue[str | None] = asyncio.Queue()
    task = chat.running.start(_write(chat, slug, user, started, question, events))
    return _follow(task, events)


async def _start(
    workspace: Workspace, asker: Asker, conversation_id: UUID, question: Question, text: str
) -> _Started | MessageOut:
    session, tenant_id = workspace.session, workspace.tenant_id
    # Locked: a second question for the same conversation waits here and then sees the first.
    conversation = await find(workspace, conversation_id, lock=True)
    asked = await conversations.find_question(
        session, tenant_id, conversation_id, question.client_message_id
    )
    answer = await conversations.find_answer(session, tenant_id, asked.id) if asked else None
    if answer and answer.status == "complete":
        cited = await conversations.citations(session, tenant_id, workspace.user.id, [answer.id])
        return message_out(answer, [citation_out(c, available) for c, available in cited])
    if await conversations.is_answering(session, tenant_id, conversation_id):
        raise ApiError(
            409, "message_in_progress", "Wait for the current answer to finish, or stop it"
        )
    # In this transaction, so a refused question is neither saved nor counted.
    chat_id = await answering.reserve(workspace, asker.settings)
    if asked and answer:
        question_id, answer_id, text = asked.id, answer.id, asked.content
        await conversations.restart_answer(session, tenant_id, answer_id)
    else:
        question_id, answer_id = await conversations.add_question(
            session, tenant_id, conversation_id, question.client_message_id, text
        )
    if conversation.title is None:
        line = " ".join(text.split())
        conversation.title = (
            line if len(line) <= TITLE_CHARS else line[: TITLE_CHARS - 1].rstrip() + "…"
        )
    await conversations.touch(session, tenant_id, conversation_id)
    earlier = await conversations.earlier_questions(
        session, tenant_id, conversation_id, question_id, EARLIER_QUESTIONS
    )
    return _Started(answer_id, text, chat_id, earlier)


async def _follow(
    task: asyncio.Task[None], events: asyncio.Queue[str | None]
) -> AsyncGenerator[str]:
    try:
        while True:
            try:
                event = await asyncio.wait_for(events.get(), KEEP_ALIVE_SECONDS)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if event is None:
                return
            yield event
    finally:
        task.cancel()  # does nothing once the answer is finished


async def _replay(answer: MessageOut) -> AsyncGenerator[str]:
    yield _event("token", text=answer.content)
    yield _event("citations", sources=[c.model_dump(mode="json") for c in answer.citations])
    yield _event(
        "done",
        message_id=str(answer.id),
        citation_status=answer.citation_status,
        text=answer.content,
        cut_short=answer.error_code == "answer_cut_short",
    )


async def _write(
    chat: Chat,
    slug: str,
    user: CurrentUser,
    started: _Started,
    question: Question,
    events: asyncio.Queue[str | None],
) -> None:
    progress = _Progress()

    async def save(status: str, checked: CheckedAnswer, **values: Any) -> bool:
        """In its own task, so that being told to stop can't undo a half-finished save."""
        work = _save(chat, slug, user, started.answer_id, progress.sources, checked, status, values)
        return await asyncio.shield(chat.running.start(work))

    try:
        try:
            async with asyncio.timeout(LONGEST_ANSWER_SECONDS):
                answer = await _generate(chat, slug, user, started, question, events, progress)
        except asyncio.CancelledError:
            await save("cancelled", _partial(progress))
            return
        except Exception as exc:
            error = _explain(exc)
            await save("failed", _partial(progress), error_code=error.code)
            events.put_nowait(_error_event(error))
            return
        checked = CheckedAnswer(answer.text, answer.status, [s.label for s in answer.citations])
        await save(
            "complete",
            checked,
            citation_status=answer.status,
            model=answer.model,
            error_code="answer_cut_short" if answer.cut_short else None,
        )
        events.put_nowait(
            _event(
                "citations", sources=[_cited(s).model_dump(mode="json") for s in answer.citations]
            )
        )
        events.put_nowait(
            _event(
                "done",
                message_id=str(started.answer_id),
                citation_status=answer.status,
                text=answer.text,
                cut_short=answer.cut_short,
            )
        )
    except Exception as exc:  # it couldn't be saved
        logger.exception("answer not saved")
        events.put_nowait(_error_event(_explain(exc)))
    finally:
        events.put_nowait(None)


async def _generate(
    chat: Chat,
    slug: str,
    user: CurrentUser,
    started: _Started,
    question: Question,
    events: asyncio.Queue[str | None],
    progress: _Progress,
) -> Answer:
    answer = None
    work = answering.answer_reserved(
        chat.asker,
        slug,
        user,
        started.question,
        started.chat_id,
        collection_ids=question.collection_ids,
        earlier=started.earlier,
    )
    async with aclosing(work) as steps:
        async for step in steps:
            match step:
                case Stage(name):
                    events.put_nowait(_event("status", stage=name))
                case Sources(found):
                    progress.sources = found
                case Token(text):
                    progress.text += text
                    events.put_nowait(_event("token", text=text))
                case Answer():
                    answer = step
    assert answer  # noqa: S101 -- it ends with one or raises
    return answer


def _partial(progress: _Progress) -> CheckedAnswer:
    return check_partial(progress.text, {source.label for source in progress.sources})


def _explain(exc: Exception) -> ApiError:
    if isinstance(exc, ApiError):
        return exc
    if isinstance(exc, TimeoutError):
        return ApiError(503, "provider_unavailable", "The AI model took too long. Try again.")
    logger.exception("answer failed")
    return ApiError(500, "internal_error", "Something went wrong on our side")


async def _save(
    chat: Chat,
    slug: str,
    user: CurrentUser,
    answer_id: UUID,
    sources: list[Source],
    checked: CheckedAnswer,
    status: str,
    values: dict[str, Any],
) -> bool:
    try:
        async with open_workspace(slug, chat.asker.sessions, user) as workspace:
            rows = [
                MessageCitation(
                    tenant_id=workspace.tenant_id,
                    message_id=answer_id,
                    source_label=source.label,
                    document_id=source.candidate.document_id,
                    version_id=source.candidate.version_id,
                    chunk_id=source.candidate.chunk_id,
                    document_title=source.candidate.title,
                    heading=source.candidate.heading,
                    page_start=source.page_start,
                    page_end=source.page_end,
                    snippet=source.snippet,
                )
                for source in sources
                if source.label in checked.cited
            ]
            return await conversations.finish_answer(
                workspace.session,
                workspace.tenant_id,
                answer_id,
                rows,
                content=checked.text,
                status=status,
                **values,
            )
    except ApiError:  # removed from the organization meanwhile
        return False


def _cited(source: Source) -> CitationOut:
    found = source.candidate
    return CitationOut(
        source_id=source.label,
        available=True,
        document_id=found.document_id,
        document_title=found.title,
        heading=found.heading,
        page_start=source.page_start,
        page_end=source.page_end,
        snippet=source.snippet,
    )


def _event(name: str, **data: Any) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _error_event(error: ApiError) -> str:
    details = dict(error.details)
    if retry_after := (error.headers or {}).get("Retry-After"):
        details["retry_after"] = int(retry_after)
    body = {
        "code": error.code,
        "message": error.message,
        "request_id": request_id_var.get() or "",
        "details": details,
    }
    return _event("error", error=body)
