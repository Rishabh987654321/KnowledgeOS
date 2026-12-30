"""Traces and logs say how long things took, never what anybody wrote."""

import logging
from collections.abc import Iterator
from typing import Any

import pytest
from app.repositories import retrieval
from knowledgeos_common.logging import JsonFormatter
from knowledgeos_common.scanner import NoScanner
from knowledgeos_common.storage import S3Storage
from knowledgeos_common.tracing import configure_tracing, stop_tracing, traced
from knowledgeos_db import create_session_factory
from knowledgeos_rag.embeddings import FakeEmbeddings
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy.ext.asyncio import AsyncEngine
from support import Org, create_collection, upload_document
from worker.ingest import Tools
from worker.queue import claim
from worker.runner import run_job

STREAM = "/orgs/{slug}/conversations/{conversation_id}/messages/stream"
SECRETS = ("zanzibar", "quokka", "marmalade")  # in the document, its name and the question


@pytest.fixture
def spans() -> Iterator[InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    configure_tracing("test", processor=SimpleSpanProcessor(exporter))
    yield exporter
    stop_tracing()


@pytest.fixture
def lines() -> Iterator[list[str]]:
    """What would be written to the log, by our own formatter."""
    found: list[str] = []

    class Keep(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            found.append(self.format(record))

    handler = Keep()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    yield found
    root.removeHandler(handler)
    root.setLevel(level)


def everything(spans: InMemorySpanExporter) -> str:
    return "\n".join(str(span.to_json()) for span in spans.get_finished_spans()).lower()


async def index(org: Org, worker_engine: AsyncEngine, storage: S3Storage, content: bytes) -> None:
    collection = await create_collection(org)
    await upload_document(
        org, org["member"], collection, filename="Marmalade plan.md", content=content
    )
    sessions = create_session_factory(worker_engine)
    job = await claim(sessions)
    assert job
    await run_job(Tools(sessions, storage, FakeEmbeddings(), NoScanner()), job)


async def ask(org: Org, question: str, expect: int = 200) -> Any:
    chat = await org["member"].call("POST", f"{org.path}/conversations", expect=201)
    return await org["member"].call(
        "POST",
        f"{org.path}/conversations/{chat.json()['id']}/messages/stream",
        json={"client_message_id": "0193e9a0-0000-7000-8000-000000000001", "message": question},
        expect=expect,
    )


async def test_every_stage_is_timed_and_nothing_written_is_recorded(
    acme: Org,
    worker_engine: AsyncEngine,
    storage: S3Storage,
    spans: InMemorySpanExporter,
    lines: list[str],
) -> None:
    await index(acme, worker_engine, storage, b"# Zanzibar\n\nThe zanzibar office has nine rooms.")
    answer = await ask(acme, "How many rooms has the zanzibar office, quokka?")
    assert "nine rooms" in answer.text
    await acme["member"].call("GET", f"{acme.path}/documents?q=quokka", expect=200)

    finished = {span.name: span for span in spans.get_finished_spans()}
    job, request = finished["job ingest"], finished[f"POST {STREAM}"]
    for parent, stages in (
        (job, ("validate", "scan", "parse", "chunk", "embed", "index")),
        (request, ("search", "build prompt", "generate", "check citations")),
    ):
        for stage in stages:
            found = [
                span
                for span in spans.get_finished_spans()
                if span.name == stage and span.parent and parent.context
                if span.parent.span_id == parent.context.span_id
            ]
            assert found, stage
    assert request.attributes
    assert request.attributes["http.response.status_code"] == 200
    assert str(request.attributes["request_id"]).startswith("req_")
    assert finished["build prompt"].attributes
    assert finished["build prompt"].attributes["chunk_ids"]
    written = everything(spans) + "\n".join(lines).lower()
    assert "req_" in written
    assert "@" not in everything(spans)  # nobody's address either
    for secret in (*SECRETS, "nine rooms"):
        assert secret not in written


async def test_an_error_leaves_only_its_kind(
    acme: Org,
    worker_engine: AsyncEngine,
    storage: S3Storage,
    spans: InMemorySpanExporter,
    lines: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await index(acme, worker_engine, storage, b"zanzibar")

    async def broken(*_: object, **__: object) -> None:
        raise RuntimeError("quokka in the SQL parameters")

    monkeypatch.setattr(retrieval, "search", broken)
    await ask(acme, "marmalade?")
    search = next(span for span in spans.get_finished_spans() if span.name == "search")
    assert search.attributes
    assert search.attributes["error_code"] == "RuntimeError"
    assert not search.events  # where OpenTelemetry would put the message and the traceback
    assert not search.status.description
    written = everything(spans) + "\n".join(lines).lower()
    assert "runtimeerror" in written
    assert not [secret for secret in SECRETS if secret in written]


def test_only_known_attributes_are_kept(spans: InMemorySpanExporter) -> None:
    with traced("x", count=3, question="quokka") as trace:
        trace.add(text="quokka", model="m", stage=None)
    [span] = spans.get_finished_spans()
    assert dict(span.attributes or {}) == {"count": 3, "model": "m"}


def test_off_by_default() -> None:
    stop_tracing()
    with traced("x", parent=True) as trace:
        trace.add(count=1)
        trace.fail("nothing happens")
