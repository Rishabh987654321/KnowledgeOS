"""Turns text into vectors. Cloudflare in real use, a fake one in tests."""

import asyncio
import hashlib
import logging
import math
import random
import re
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import asynccontextmanager
from typing import Any, Literal, Protocol, Self

import httpx
from knowledgeos_common.settings import AppEnv, CommonSettings
from pydantic import SecretStr, model_validator

logger = logging.getLogger("rag.embeddings")

DIMENSIONS = 1024
MODEL = "@cf/baai/bge-m3"
BATCH_TEXTS = 32
BATCH_CHARS = 60_000
ATTEMPTS = 4
DAILY_QUOTA_USED = 3036  # Cloudflare's own code: no more today


class EmbeddingSettings(CommonSettings):
    embedding_provider: Literal["fake", "cloudflare"] = "fake"
    cloudflare_account_id: str | None = None
    cloudflare_api_token: SecretStr | None = None

    @model_validator(mode="after")
    def provider_is_usable(self) -> Self:
        if self.embedding_provider == "cloudflare":
            for name in ("cloudflare_account_id", "cloudflare_api_token"):
                if not getattr(self, name):
                    raise ValueError(f"{name.upper()} is needed with EMBEDDING_PROVIDER=cloudflare")
        elif self.app_env not in (AppEnv.development, AppEnv.test):
            raise ValueError("EMBEDDING_PROVIDER=fake finds nothing useful: use cloudflare")
        return self


class EmbeddingError(Exception):
    """Temporary: worth trying again later."""

    code = "embedding_unavailable"


class EmbeddingQuotaError(EmbeddingError):
    """The free daily allowance is used up. It resets at 00:00 UTC."""

    code = "embedding_quota_used"


class EmbeddingRefusedError(EmbeddingError):
    """The account, token or model is wrong. Someone has to fix the settings."""

    code = "embedding_refused"


class EmbeddingProvider(Protocol):
    @property
    def provider(self) -> str: ...
    @property
    def model(self) -> str: ...

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


def check_vectors(vectors: Any, expected: int) -> list[list[float]]:
    """A wrong size means a different model, whose vectors must never be mixed with ours."""
    if (
        not isinstance(vectors, list)
        or len(vectors) != expected
        or any(len(vector) != DIMENSIONS for vector in vectors)
        or not all(math.isfinite(value) for vector in vectors for value in vector)
    ):
        raise EmbeddingRefusedError("unexpected vectors")
    return vectors


def batches(texts: Sequence[str]) -> Iterator[list[str]]:
    batch: list[str] = []
    size = 0
    for text in texts:
        if batch and (len(batch) >= BATCH_TEXTS or size + len(text) > BATCH_CHARS):
            yield batch
            batch, size = [], 0
        batch.append(text)
        size += len(text)
    if batch:
        yield batch


class CloudflareEmbeddings:
    provider = "cloudflare"
    model = MODEL

    def __init__(self, client: httpx.AsyncClient, account_id: str, *, pause: float = 1.0) -> None:
        self._client = client
        self._path = f"/client/v4/accounts/{account_id}/ai/run/{MODEL}"
        self._pause = pause

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for batch in batches(texts):
            vectors += await self._batch(batch)
        return vectors

    async def _batch(self, texts: list[str]) -> list[list[float]]:
        for attempt in range(1, ATTEMPTS + 1):
            wait = self._pause * 2 ** (attempt - 1) * random.uniform(1, 1.5)  # noqa: S311
            try:
                response = await self._client.post(self._path, json={"text": texts})
            except httpx.TransportError:
                response = None
            if response is not None:
                if response.is_success:
                    return check_vectors(_data(response), len(texts))
                codes = error_codes(response)
                if DAILY_QUOTA_USED in codes:
                    raise EmbeddingQuotaError
                if response.status_code not in (408, 429) and response.status_code < 500:
                    logger.error("embedding refused", extra={"status": response.status_code})
                    raise EmbeddingRefusedError
                after = response.headers.get("retry-after", "")
                if after.isdigit():
                    wait = max(wait, min(int(after), 30))
            if attempt < ATTEMPTS:
                await asyncio.sleep(wait)
        raise EmbeddingError


def json_body(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _data(response: httpx.Response) -> Any:
    return (json_body(response).get("result") or {}).get("data")


def error_codes(response: httpx.Response) -> set[Any]:
    errors = json_body(response).get("errors") or []
    return {error.get("code") for error in errors if isinstance(error, dict)}


class FakeEmbeddings:
    """Needs no network. Texts that share words get similar vectors, which is enough for tests."""

    provider = "fake"
    model = "fake"

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * DIMENSIONS
        for word in re.findall(r"\w+", text.lower()) or [""]:
            digest = hashlib.sha256(word.encode()).digest()
            vector[int.from_bytes(digest[:4]) % DIMENSIONS] += 1.0
        length = math.sqrt(sum(value * value for value in vector))
        return [value / length for value in vector]


def cloudflare_client(settings: EmbeddingSettings) -> httpx.AsyncClient:
    assert settings.cloudflare_api_token  # noqa: S101 -- checked when settings load
    return httpx.AsyncClient(
        base_url="https://api.cloudflare.com",
        headers={"Authorization": f"Bearer {settings.cloudflare_api_token.get_secret_value()}"},
        timeout=httpx.Timeout(60, connect=10),
    )


@asynccontextmanager
async def open_embeddings(settings: EmbeddingSettings) -> AsyncIterator[EmbeddingProvider]:
    if settings.embedding_provider == "fake":
        yield FakeEmbeddings()
        return
    assert settings.cloudflare_account_id  # noqa: S101 -- checked when settings load
    async with cloudflare_client(settings) as client:
        yield CloudflareEmbeddings(client, settings.cloudflare_account_id)
