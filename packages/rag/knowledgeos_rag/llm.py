"""Models that write answers, streamed piece by piece. Groq, Cloudflare, or a fake one in tests."""

import asyncio
import json
import logging
import math
import re
import time
from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx

from knowledgeos_rag.context import NO_ANSWER, Prompt
from knowledgeos_rag.embeddings import DAILY_QUOTA_USED, error_codes

logger = logging.getLogger("rag.llm")

ANSWER_TOKENS = 1000  # includes the model's hidden reasoning
LONGEST_ANSWER_SECONDS = 90


class LLMError(Exception):
    """This model can't answer now, but another one might."""


class LLMBusyError(LLMError):
    """A rate limit or daily quota."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("busy")
        self.retry_after = retry_after


class AnswerInterruptedError(Exception):
    """It broke after part of the answer was already shown, so no other model can take over."""


@dataclass(frozen=True)
class Finish:
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cut_short: bool = False


class LLM(Protocol):
    @property
    def provider(self) -> str: ...
    @property
    def model(self) -> str: ...

    def stream(self, prompt: Prompt) -> AsyncGenerator[str | Finish]:
        """Text, then exactly one Finish."""
        ...


class ChatCompletions:
    """The API format that Groq and Cloudflare share."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        provider: str,
        path: str,
        model: str,
        options: dict[str, Any] | None = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self._client = client
        self._path = path
        self._body = {
            "model": model,
            "stream": True,
            "stream_options": {"include_usage": True},
            "max_completion_tokens": ANSWER_TOKENS,
            "reasoning_effort": "low",
            "temperature": 0.2,
            **(options or {}),
        }

    async def stream(self, prompt: Prompt) -> AsyncGenerator[str | Finish]:
        body = {
            **self._body,
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ],
        }
        usage: dict[str, Any] = {}
        reason = None
        deadline = time.monotonic() + LONGEST_ANSWER_SECONDS
        try:
            async with self._client.stream("POST", self._path, json=body) as response:
                if not response.is_success:
                    await response.aread()
                    raise self._refusal(response)
                async for line in response.aiter_lines():
                    if time.monotonic() > deadline:
                        raise LLMError("too slow")
                    chunk = _chunk(line)
                    usage = chunk.get("usage") or usage  # the last one holds the totals
                    for choice in chunk.get("choices") or []:
                        reason = choice.get("finish_reason") or reason
                        # Some models also send their reasoning, under another name. Not shown.
                        if text := (choice.get("delta") or {}).get("content"):
                            yield text
        except httpx.HTTPError as exc:
            raise LLMError("connection failed") from exc
        if reason is None:
            raise LLMError("ended early")
        yield Finish(
            self.provider,
            self.model,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            cut_short=reason == "length",
        )

    def _refusal(self, response: httpx.Response) -> LLMError:
        details = {"provider": self.provider, "status": response.status_code}
        if response.status_code == 429:
            logger.info("model busy", extra=details)
            if DAILY_QUOTA_USED in error_codes(response):
                return LLMBusyError(seconds_until_midnight())
            return LLMBusyError(_seconds(response.headers.get("retry-after", "")))
        if response.status_code >= 500:
            logger.warning("model unavailable", extra=details)
        else:  # a wrong key or a request it can't accept: someone has to look at this
            logger.error("model refused the request", extra=details)
        return LLMError("refused")


def _chunk(line: str) -> dict[str, Any]:
    data = line.removeprefix("data:").strip()
    if not line.startswith("data:") or data == "[DONE]":
        return {}
    try:
        chunk = json.loads(data)
    except ValueError as exc:
        raise LLMError("unreadable reply") from exc
    if not isinstance(chunk, dict) or chunk.get("error"):
        raise LLMError("error in the reply")
    return chunk


def _seconds(value: str) -> int:
    try:
        return max(1, math.ceil(float(value)))
    except ValueError, OverflowError:
        return 60


def seconds_until_midnight() -> int:
    """Until 00:00 UTC, when daily allowances start again."""
    now = datetime.now(UTC)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return math.ceil((midnight - now).total_seconds())


async def generate(llms: Sequence[LLM], prompt: Prompt) -> AsyncGenerator[str | Finish]:
    """Uses the first model that answers. Every Finish is passed on, because its tokens are spent
    even when the model said nothing."""
    waits = []
    for llm in llms:
        started = False
        try:
            async with aclosing(llm.stream(prompt)) as pieces:
                async for piece in pieces:
                    if isinstance(piece, str) and not started:
                        piece = piece.lstrip()
                        if not piece:
                            continue
                        started = True
                    yield piece
        except LLMError as exc:
            if started:
                raise AnswerInterruptedError from exc
            if isinstance(exc, LLMBusyError):
                waits.append(exc.retry_after)
            continue
        if started:
            return
        logger.warning("model gave an empty answer", extra={"provider": llm.provider})
    if waits:
        raise LLMBusyError(min(waits))
    raise LLMError("no model answered")


class FakeLLM:
    """Needs no network. Quotes the source sentence that shares the most words with the question."""

    provider = "fake"
    model = "fake"

    async def stream(self, prompt: Prompt) -> AsyncGenerator[str | Finish]:
        # Lets browser tests see every way an answer can go.
        if "act busy" in prompt.question:
            raise LLMBusyError(90)
        if "write slowly" in prompt.question:
            for number in range(1, 201):
                yield f"Sentence number {number} [S1]. "
                await asyncio.sleep(0.05)
        if "break midway" in prompt.question:
            yield "This is the first half [S1]. "
            raise LLMError("asked to break")
        wanted = _words(prompt.question)
        best, answer = 1, NO_ANSWER
        for label, body in re.findall(
            r'<source id="(S\d+)"[^>]*>\n(.*?)\n</source>', prompt.user, re.DOTALL
        ):
            for sentence in re.split(r"(?<=[.!?])\s+|\n+", body):
                if (shared := len(wanted & _words(sentence))) > best:
                    best, answer = shared, f"{sentence} [{label}]"
        for word in re.findall(r"\S+\s*", answer):
            yield word
        yield Finish("fake", "fake", len(prompt.user.split()), len(answer.split()))


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"\w+", text.lower()) if len(word) > 3}
