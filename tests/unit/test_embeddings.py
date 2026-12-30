import json
from collections.abc import Callable

import httpx
import pytest
from knowledgeos_common.settings import ConfigError, load_settings
from knowledgeos_rag.embeddings import (
    ATTEMPTS,
    BATCH_CHARS,
    BATCH_TEXTS,
    DIMENSIONS,
    CloudflareEmbeddings,
    EmbeddingError,
    EmbeddingQuotaError,
    EmbeddingRefusedError,
    EmbeddingSettings,
    FakeEmbeddings,
    batches,
)

Handler = Callable[[httpx.Request], httpx.Response]


def provider(handler: Handler) -> CloudflareEmbeddings:
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.cloudflare.com"
    )
    return CloudflareEmbeddings(client, "account", pause=0)


def good(request: httpx.Request) -> httpx.Response:
    texts = json.loads(request.content)["text"]
    return httpx.Response(200, json={"result": {"data": [[float(len(t))] * 1024 for t in texts]}})


def failure(status: int, code: int = 0) -> httpx.Response:
    return httpx.Response(status, json={"errors": [{"code": code, "message": "no"}]})


async def test_batches_keep_the_order() -> None:
    sizes = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/client/v4/accounts/account/ai/run/@cf/baai/bge-m3"
        sizes.append(len(json.loads(request.content)["text"]))
        return good(request)

    texts = ["x" * n for n in range(1, BATCH_TEXTS * 2 + 6)]
    vectors = await provider(handler).embed(texts)
    assert sizes == [BATCH_TEXTS, BATCH_TEXTS, 5]
    assert [vector[0] for vector in vectors] == [float(len(text)) for text in texts]


def test_batches_are_limited_by_size_too() -> None:
    long = "x" * (BATCH_CHARS // 2 + 1)
    assert [len(batch) for batch in batches([long, long, "a", long])] == [1, 2, 1]


@pytest.mark.parametrize("status", [429, 500, 503, 408])
async def test_temporary_errors_are_retried(status: int) -> None:
    answers = [failure(status), failure(status)]
    vectors = await provider(lambda r: answers.pop() if answers else good(r)).embed(["a"])
    assert len(vectors) == 1


async def test_gives_up_after_a_few_attempts() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        raise httpx.ConnectError("down")

    with pytest.raises(EmbeddingError) as error:
        await provider(handler).embed(["a"])
    assert type(error.value) is EmbeddingError
    assert len(calls) == ATTEMPTS


@pytest.mark.parametrize(
    ("status", "code", "expected"),
    [
        (429, 3036, EmbeddingQuotaError),
        (401, 10000, EmbeddingRefusedError),
        (400, 5007, EmbeddingRefusedError),
    ],
)
async def test_hopeless_errors_are_not_retried(
    status: int, code: int, expected: type[EmbeddingError]
) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return failure(status, code)

    with pytest.raises(expected):
        await provider(handler).embed(["a"])
    assert len(calls) == 1


@pytest.mark.parametrize(
    "result",
    [
        {"data": [[0.1] * 768]},
        {"data": []},
        {"data": None},
        None,
    ],
)
async def test_vectors_of_the_wrong_shape_are_refused(result: object) -> None:
    with pytest.raises(EmbeddingRefusedError):
        await provider(lambda _: httpx.Response(200, json={"result": result})).embed(["a"])


async def test_fake_vectors_are_stable_and_reflect_shared_words() -> None:
    first, again, near, far = await FakeEmbeddings().embed(
        ["annual leave days", "annual leave days", "annual leave policy", "server outage"]
    )

    def similarity(a: list[float], b: list[float]) -> float:
        return sum(x * y for x, y in zip(a, b, strict=True))

    assert first == again
    assert len(first) == DIMENSIONS
    assert similarity(first, near) > similarity(first, far)


def test_settings_name_what_is_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pytest.TempPathFactory
) -> None:
    monkeypatch.chdir(str(tmp_path))
    monkeypatch.setenv("EMBEDDING_PROVIDER", "cloudflare")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    with pytest.raises(ConfigError, match="CLOUDFLARE_API_TOKEN"):
        load_settings(EmbeddingSettings)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "fake")
    load_settings(EmbeddingSettings)
    monkeypatch.setenv("APP_ENV", "demo")
    with pytest.raises(ConfigError, match="EMBEDDING_PROVIDER"):
        load_settings(EmbeddingSettings)
