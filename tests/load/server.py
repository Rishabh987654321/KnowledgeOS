"""The real API with made-up models that take as long as real ones."""

import asyncio
import json
import os
from collections.abc import AsyncGenerator, Sequence
from typing import Any

from app.core.tokens import TokenVerifier
from fastapi import FastAPI
from knowledgeos_rag.context import Prompt
from knowledgeos_rag.embeddings import FakeEmbeddings
from knowledgeos_rag.llm import FakeLLM, Finish
from knowledgeos_rag.rerank import FakeReranker
from support import AUDIENCE, ISSUER, create_test_app

PER_PERSON, PER_ORGANIZATION = 5, 12


class SlowEmbeddings(FakeEmbeddings):
    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        await asyncio.sleep(0.3)
        return await super().embed(texts)


class SlowReranker(FakeReranker):
    async def scores(self, question: str, passages: Sequence[str]) -> list[float]:
        await asyncio.sleep(0.3)
        return await super().scores(question, passages)


class SlowLLM(FakeLLM):
    async def stream(self, prompt: Prompt) -> AsyncGenerator[str | Finish]:
        await asyncio.sleep(1)
        async for piece in super().stream(prompt):
            await asyncio.sleep(0.05)
            yield piece


def create() -> FastAPI:
    import knowledgeos_rag.providers as providers

    providers.FakeLLM = SlowLLM  # type: ignore[misc]
    providers.FakeReranker = SlowReranker  # type: ignore[misc]
    providers.open_embeddings.__globals__["FakeEmbeddings"] = SlowEmbeddings
    app = create_test_app(os.environ["DATABASE_URL"])
    keys = json.loads(os.environ["TEST_KEYS"])  # the other process signs people in

    async def their_keys() -> dict[str, Any]:
        return keys

    app.state.token_verifier = TokenVerifier(their_keys, issuer=ISSUER, audience=AUDIENCE)
    app.state.settings.__dict__.update(
        max_chats_per_user_day=PER_PERSON,
        max_chats_per_tenant_day=PER_ORGANIZATION,
        max_chats_global_day=100_000,
        max_documents_per_tenant=20,
    )
    return app
