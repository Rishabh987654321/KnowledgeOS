"""One question, from the usage limits to an answer with checked citations.

No transaction is open while a model works. Membership is checked again each time one is opened.
"""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from knowledgeos_common.tracing import traced
from knowledgeos_db.session import SessionFactory
from knowledgeos_rag.citations import NO_ANSWER_TEXT, CitationStatus, check_citations
from knowledgeos_rag.context import NO_ANSWER, Source, build_prompt, repeats_rules
from knowledgeos_rag.embeddings import EmbeddingError
from knowledgeos_rag.llm import (
    AnswerInterruptedError,
    Finish,
    LLMBusyError,
    LLMError,
    generate,
    seconds_until_midnight,
)
from knowledgeos_rag.providers import Providers
from knowledgeos_rag.rerank import RerankError
from knowledgeos_rag.retrieval import Candidate
from knowledgeos_rag.tokens import count_tokens

from app.core.config import ApiSettings
from app.core.dependencies import CurrentUser, Workspace, open_workspace
from app.core.errors import ApiError
from app.repositories import retrieval, usage
from app.repositories.usage import Spent

logger = logging.getLogger("app.answers")

MAX_QUESTION_CHARS = 2000
SEARCH_MODEL_SECONDS = 10  # a slow embedding or reranker is skipped, not waited for


@dataclass(frozen=True)
class Stage:
    name: Literal["retrieving", "reranking", "generating"]


@dataclass(frozen=True)
class Token:
    text: str


@dataclass(frozen=True)
class Sources:
    """What the model was given. Kept on the server, to check an answer that is stopped midway."""

    found: list[Source]


@dataclass(frozen=True)
class Answer:
    """The checked text replaces the streamed one: unknown citations are gone from it."""

    text: str
    status: CitationStatus
    citations: list[Source]
    cut_short: bool = False
    model: str | None = None


@dataclass(frozen=True)
class Asker:
    sessions: SessionFactory
    providers: Providers
    settings: ApiSettings


@dataclass
class _Tally:
    spent: list[Spent] = field(default_factory=list)
    answered: bool = False
    failed: bool = False


async def ask(
    asker: Asker,
    slug: str,
    user: CurrentUser,
    question: str,
    collection_ids: Sequence[UUID] | None = None,
) -> AsyncGenerator[Stage | Token | Sources | Answer]:
    """One question on its own, without a conversation."""
    question = clean_question(question)
    async with open_workspace(slug, asker.sessions, user) as workspace:
        chat_id = await reserve(workspace, asker.settings)
    work = answer_reserved(asker, slug, user, question, chat_id, collection_ids=collection_ids)
    async with aclosing(work) as events:
        async for event in events:
            yield event


def clean_question(question: str) -> str:
    question = question.strip()
    if not question or len(question) > MAX_QUESTION_CHARS or "\x00" in question:
        raise ApiError(
            422, "validation_error", f"Ask a question of up to {MAX_QUESTION_CHARS} characters"
        )
    return question


async def answer_reserved(
    asker: Asker,
    slug: str,
    user: CurrentUser,
    question: str,
    chat_id: UUID,
    *,
    collection_ids: Sequence[UUID] | None = None,
    earlier: Sequence[str] = (),
) -> AsyncGenerator[Stage | Token | Sources | Answer]:
    """`chat_id` comes from `reserve`. It is given back if no model answers."""
    tally = _Tally()
    try:
        # Closed at once when the reader leaves, which also ends the request to the model.
        answering = _answer(asker, slug, user, question, collection_ids, earlier, tally)
        async with aclosing(answering) as events:
            async for event in events:
                yield event
    except Exception as exc:
        tally.failed = True
        if not isinstance(exc, LLMError | AnswerInterruptedError):
            raise
        if not isinstance(exc, LLMBusyError):
            raise ApiError(
                503, "provider_unavailable", "The AI model stopped responding. Try again."
            ) from exc
        raise ApiError(
            429,
            "provider_quota_exceeded",
            "The free AI models are busy or have reached their limit. Try again later.",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    finally:
        await _settle(asker, slug, user, chat_id, tally)


async def reserve(workspace: Workspace, limits: ApiSettings) -> UUID:
    """Counts the question before anything is spent on it, or refuses it."""
    everyone = await usage.count_chat(workspace.session)  # first: it makes the others wait
    mine, ours = await usage.chats_today(workspace.session, workspace.tenant_id, workspace.user.id)
    for used, limit, scope, message in (
        (mine, limits.max_chats_per_user_day, "user", "You've asked today's"),
        (
            ours,
            limits.max_chats_per_tenant_day,
            "tenant",
            "Your team has asked today's",
        ),
        (everyone - 1, limits.max_chats_global_day, "app", "KnowledgeOS has answered today's"),
    ):
        if used >= limit:  # raising also undoes the count
            raise ApiError(
                429,
                "quota_exceeded",
                f"{message} {limit} questions. More are available tomorrow.",
                details={"scope": scope, "limit": limit},
                headers={"Retry-After": str(seconds_until_midnight())},
            )
    return await usage.add_chat(workspace.session, workspace.tenant_id, workspace.user.id)


async def _settle(asker: Asker, slug: str, user: CurrentUser, chat_id: UUID, tally: _Tally) -> None:
    try:
        async with open_workspace(slug, asker.sessions, user) as workspace:
            await usage.record(
                workspace.session, workspace.tenant_id, user.id, chat_id, tally.spent
            )
            # Someone who stops it early keeps it counted, or stopping would get around the limit.
            if tally.failed and not tally.answered:
                await usage.give_back_chat(workspace.session, workspace.tenant_id, chat_id)
    except ApiError:  # removed from the organization meanwhile: the question stays counted
        logger.info("usage not recorded")


async def _answer(
    asker: Asker,
    slug: str,
    user: CurrentUser,
    question: str,
    collection_ids: Sequence[UUID] | None,
    earlier: Sequence[str],
    tally: _Tally,
) -> AsyncGenerator[Stage | Token | Sources | Answer]:
    started = time.monotonic()
    yield Stage("retrieving")
    embeddings = asker.providers.embeddings
    queries = search_queries(question, earlier)
    vectors = await embed_questions(asker.providers, queries, tally.spent)
    with traced("search") as trace:
        async with open_workspace(slug, asker.sessions, user) as workspace:
            candidates = await retrieval.search(
                workspace.session,
                workspace.tenant_id,
                user.id,
                queries=queries,
                embeddings=vectors,
                embedding_model=embeddings.model,
                collection_ids=collection_ids,
            )
            trace.add(tenant_id=str(workspace.tenant_id), count=len(candidates))
    if not candidates:
        tally.answered = True
        yield Answer(NO_ANSWER_TEXT, "insufficient_evidence", [])
        return

    if asker.providers.reranker:
        yield Stage("reranking")
    candidates = await rerank(asker.providers, queries[-1], candidates, tally.spent)
    with traced("build prompt") as trace:
        prompt = await asyncio.to_thread(build_prompt, question, candidates, earlier)
        trace.add(
            count=len(prompt.sources),
            chunk_ids=[str(source.candidate.chunk_id) for source in prompt.sources],
        )
    yield Sources(prompt.sources)

    yield Stage("generating")
    text, shown, cut_short, model = "", 0, False, None
    with traced("generate") as trace:
        async with aclosing(generate(asker.providers.llms, prompt)) as pieces:
            async for piece in pieces:
                if isinstance(piece, Finish):
                    tally.spent.append(
                        Spent(
                            "chat",
                            piece.provider,
                            piece.model,
                            piece.input_tokens,
                            piece.output_tokens,
                        )
                    )
                    cut_short, model = piece.cut_short, piece.model
                    trace.add(
                        provider=piece.provider,
                        model=piece.model,
                        input_tokens=piece.input_tokens,
                        output_tokens=piece.output_tokens,
                    )
                    logger.info(
                        "model finished",
                        extra={
                            "provider": piece.provider,
                            "input_tokens": piece.input_tokens,
                            "output_tokens": piece.output_tokens,
                            "duration_ms": round((time.monotonic() - started) * 1000),
                        },
                    )
                    continue
                tally.answered = True  # it can't be given back once part of it is shown
                text += piece
                if repeats_rules(text[-500:]):
                    continue  # nothing more is shown, and the check below replaces the rest
                if ready := _showable(text)[shown:]:
                    shown += len(ready)
                    yield Token(ready)
    if repeats_rules(text):
        logger.warning("answer repeated the instructions")
        text = NO_ANSWER
    with traced("check citations") as trace:
        checked = check_citations(text, {source.label for source in prompt.sources}, prompt.user)
        trace.add(count=len(checked.cited), answer_status=checked.status)
    sources = {source.label: source for source in prompt.sources}
    yield Answer(
        checked.text, checked.status, [sources[label] for label in checked.cited], cut_short, model
    )


def _showable(text: str) -> str:
    """Holds back the code word for "no answer", also while only its first letters have arrived."""
    text = text.replace(NO_ANSWER, "\x00").split("\x00")[0]
    for size in range(min(len(NO_ANSWER) - 1, len(text)), 0, -1):
        if text.endswith(NO_ANSWER[:size]):
            return text[:-size]
    return text


def search_queries(question: str, earlier: Sequence[str]) -> list[str]:
    """ "What about contractors?" means nothing alone, so it is also searched together with the
    question before it. The fullest one comes last."""
    if not earlier:
        return [question]
    return [question, f"{earlier[-1]}\n{question}"]


async def embed_questions(
    providers: Providers, questions: list[str], spent: list[Spent]
) -> list[list[float]] | None:
    """None means: search by keyword only. That still finds a lot, so it beats failing."""
    embeddings = providers.embeddings
    try:
        with traced("embed", provider=embeddings.provider, model=embeddings.model):
            async with asyncio.timeout(SEARCH_MODEL_SECONDS):
                vectors = await embeddings.embed(questions)
    except (EmbeddingError, TimeoutError) as exc:
        code = exc.code if isinstance(exc, EmbeddingError) else "embedding_timeout"
        logger.warning("searching by keyword only", extra={"error_code": code})
        return None
    spent.append(
        Spent("embedding", embeddings.provider, embeddings.model, sum(count_tokens(questions)))
    )
    return vectors


async def rerank(
    providers: Providers, question: str, candidates: list[Candidate], spent: list[Spent]
) -> list[Candidate]:
    reranker = providers.reranker
    if reranker is None:
        return candidates
    passages = [candidate.search_text for candidate in candidates]
    try:
        with traced("rerank", provider=reranker.provider, model=reranker.model) as trace:
            trace.add(count=len(passages))
            async with asyncio.timeout(SEARCH_MODEL_SECONDS):
                scores = await reranker.scores(question, passages)
    except (RerankError, TimeoutError) as exc:
        logger.warning("keeping the search order", extra={"error_type": type(exc).__name__})
        return candidates
    asked = count_tokens([question])[0] * len(passages)
    tokens = asked + sum(count_tokens(passages))
    spent.append(Spent("rerank", reranker.provider, reranker.model, tokens))
    order = sorted(range(len(candidates)), key=lambda index: -scores[index])
    return [candidates[index] for index in order]
