import json
from collections.abc import Callable
from contextlib import aclosing

import httpx
import pytest
from knowledgeos_rag.context import NO_ANSWER, Prompt
from knowledgeos_rag.llm import (
    LLM,
    AnswerInterruptedError,
    ChatCompletions,
    FakeLLM,
    Finish,
    LLMBusyError,
    LLMError,
    generate,
    seconds_until_midnight,
)
from knowledgeos_rag.rerank import CloudflareReranker, RerankError

PROMPT = Prompt("rules", "sources and question", "question", [])
Handler = Callable[[httpx.Request], httpx.Response]


def client(handler: Handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://ai.test")


def llm(handler: Handler, provider: str = "groq") -> ChatCompletions:
    return ChatCompletions(client(handler), provider=provider, path="/chat", model="m")


def sse(*chunks: object) -> httpx.Response:
    lines = [chunk if isinstance(chunk, str) else json.dumps(chunk) for chunk in chunks]
    return httpx.Response(200, text="".join(f"data: {line}\n\n" for line in lines))


def text(value: str) -> dict[str, object]:
    return {"choices": [{"delta": {"content": value}, "finish_reason": None}]}


def end(reason: str = "stop") -> dict[str, object]:
    return {"choices": [{"delta": {}, "finish_reason": reason}]}


USAGE = {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 3}}


async def collect(*models: LLM) -> list[str | Finish]:
    return [piece async for piece in generate(models, PROMPT)]


async def test_streams_text_and_reports_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["max_completion_tokens"] == 1000
        assert body["reasoning_effort"] == "low"
        assert [m["content"] for m in body["messages"]] == ["rules", "sources and question"]
        thinking = {"choices": [{"delta": {"reasoning": "hidden"}, "finish_reason": None}]}
        # Cloudflare puts a running count on every chunk. Only the last one is the total.
        partial = {**text("Twenty"), "usage": {"prompt_tokens": 0, "completion_tokens": 1}}
        return sse(thinking, partial, text(" days"), end(), USAGE, "[DONE]")

    assert await collect(llm(handler)) == ["Twenty", " days", Finish("groq", "m", 9, 3)]


async def test_an_answer_at_the_length_limit_is_marked() -> None:
    pieces = await collect(llm(lambda _: sse(text("Long"), end("length"), USAGE)))
    assert pieces[-1] == Finish("groq", "m", 9, 3, cut_short=True)


@pytest.mark.parametrize(
    "broken",
    [
        httpx.Response(429, headers={"retry-after": "7.2"}),
        httpx.Response(500),
        httpx.Response(401),
        httpx.Response(413),
        httpx.Response(200, text="data: not json\n\n"),
        sse({"error": {"message": "overloaded"}}),
        sse("[DONE]"),
        sse(end(), USAGE),  # everything went into hidden reasoning
        sse(text(" \n"), end(), USAGE),
    ],
)
async def test_the_fallback_answers_when_the_first_cannot(broken: httpx.Response) -> None:
    good = llm(lambda _: sse(text("Yes"), end(), USAGE), "cloudflare")
    pieces = await collect(llm(lambda _: broken), good)
    assert [p for p in pieces if isinstance(p, str)] == ["Yes"]
    assert pieces[-1] == Finish("cloudflare", "m", 9, 3)


async def test_connection_errors_use_the_fallback() -> None:
    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("secret address")

    assert (await collect(llm(down), llm(lambda _: sse(text("Yes"), end()))))[0] == "Yes"
    with pytest.raises(LLMError):
        await collect(llm(down))


async def test_no_second_answer_after_part_of_one_was_shown() -> None:
    def unused(_: httpx.Request) -> httpx.Response:
        raise AssertionError("the fallback must not start over")

    shown = []
    with pytest.raises(AnswerInterruptedError):
        async for piece in generate([llm(lambda _: sse(text("Half"))), llm(unused)], PROMPT):
            shown.append(piece)
    assert shown == ["Half"]


async def test_all_busy_says_when_to_come_back() -> None:
    def busy(wait: str) -> ChatCompletions:
        return llm(lambda _: httpx.Response(429, headers={"retry-after": wait}))

    with pytest.raises(LLMBusyError) as error:
        await collect(busy("90"), busy("7.2"))
    assert error.value.retry_after == 8
    with pytest.raises(LLMBusyError) as error:
        await collect(busy("soon"))
    assert error.value.retry_after == 60

    spent = httpx.Response(429, json={"errors": [{"code": 3036}]})
    with pytest.raises(LLMBusyError) as error:
        await collect(llm(lambda _: spent))
    assert abs(error.value.retry_after - seconds_until_midnight()) <= 2


async def test_leaving_early_closes_the_connection() -> None:
    class Endless(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self):  # type: ignore[no-untyped-def]
            while True:
                yield f"data: {json.dumps(text('more'))}\n\n".encode()

        async def aclose(self) -> None:
            self.closed = True

    stream = Endless()
    async with aclosing(
        generate([llm(lambda _: httpx.Response(200, stream=stream))], PROMPT)
    ) as pieces:
        assert await anext(pieces) == "more"
        assert not stream.closed
    assert stream.closed


async def test_the_fake_quotes_the_best_source_or_says_no() -> None:
    sources = (
        '<source id="S1" title="a">\nThe office is closed.\n</source>\n\n'
        '<source id="S2" title="b">\nStaff get twenty days of annual leave. More.\n</source>'
    )

    async def answer(question: str) -> str:
        prompt = Prompt("", sources, question, [])
        return "".join([p async for p in FakeLLM().stream(prompt) if isinstance(p, str)])

    assert await answer("How much annual leave do staff get?") == (
        "Staff get twenty days of annual leave. [S2]"
    )
    assert await answer("Who founded the company?") == NO_ANSWER


async def test_reranker_scores_keep_the_order_of_the_passages() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content) == {
            "query": "q",
            "contexts": [{"text": "a"}, {"text": "b"}],
        }
        rows = [{"id": 1, "score": 0.9}, {"id": 0, "score": 0.1}]
        return httpx.Response(200, json={"result": {"response": rows}})

    assert await CloudflareReranker(client(handler), "x").scores("q", ["a", "b"]) == [0.1, 0.9]


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(429),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"result": None}),
        httpx.Response(200, json={"result": {"response": [{"id": 0, "score": 1}]}}),
    ],
)
async def test_a_broken_reranker_reply_is_one_kind_of_error(reply: httpx.Response) -> None:
    with pytest.raises(RerankError):
        await CloudflareReranker(client(lambda _: reply), "x").scores("q", ["a", "b"])
