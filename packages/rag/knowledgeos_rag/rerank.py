"""Puts passages in order of how well they answer the question."""

import re
from collections.abc import Sequence
from typing import Protocol

import httpx

from knowledgeos_rag.embeddings import json_body

MODEL = "@cf/baai/bge-reranker-base"


class RerankError(Exception):
    """Search results are still usable in their old order."""


class Reranker(Protocol):
    @property
    def provider(self) -> str: ...
    @property
    def model(self) -> str: ...

    async def scores(self, question: str, passages: Sequence[str]) -> list[float]:
        """One per passage, in the same order. Higher is better."""
        ...


class CloudflareReranker:
    provider = "cloudflare"
    model = MODEL

    def __init__(self, client: httpx.AsyncClient, account_id: str) -> None:
        self._client = client
        self._path = f"/client/v4/accounts/{account_id}/ai/run/{MODEL}"

    async def scores(self, question: str, passages: Sequence[str]) -> list[float]:
        body = {"query": question, "contexts": [{"text": passage} for passage in passages]}
        try:
            response = await self._client.post(self._path, json=body)
        except httpx.HTTPError as exc:
            raise RerankError from exc
        if not response.is_success:
            raise RerankError
        try:
            rows = json_body(response)["result"]["response"]
            scores = {int(row["id"]): float(row["score"]) for row in rows}
            return [scores[index] for index in range(len(passages))]
        except (KeyError, TypeError, ValueError) as exc:
            raise RerankError from exc


class FakeReranker:
    """Needs no network. Counts shared words."""

    provider = "fake"
    model = "fake"

    async def scores(self, question: str, passages: Sequence[str]) -> list[float]:
        wanted = set(re.findall(r"\w+", question.lower()))
        return [float(len(wanted & set(re.findall(r"\w+", p.lower())))) for p in passages]
