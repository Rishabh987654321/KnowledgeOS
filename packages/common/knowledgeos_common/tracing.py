"""Where the time goes, stage by stage. Off unless TRACES_URL is set.

Written by hand on purpose: the automatic instrumentation would record SQL and full addresses. Only
IDs, counts, names of models and codes are recorded, never document text, questions or answers.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from opentelemetry import trace
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span, Status, StatusCode

# Anything else is dropped, so a slip can't put content in a trace.
ALLOWED_ATTRIBUTES = frozenset(
    {
        "request_id",
        "http.request.method",
        "http.route",
        "http.response.status_code",
        "tenant_id",
        "job_id",
        "job_kind",
        "attempt",
        "stage",
        "provider",
        "model",
        "count",
        "chunk_ids",
        "input_tokens",
        "output_tokens",
        "answer_status",
        "error_code",
    }
)

type Value = str | int | float | bool | list[str] | None

_provider: TracerProvider | None = None
# Ours rather than OpenTelemetry's own: answers are streamed by generators, and those may be closed
# from another place than where they were started, which its context can't handle.
_parent: ContextVar[Span | None] = ContextVar("span", default=None)


def configure_tracing(
    service: str, url: str | None = None, *, processor: SpanProcessor | None = None
) -> None:
    """Each service calls it once at the start, and `stop_tracing` at the end."""
    global _provider
    stop_tracing()
    if url:
        # Slow to import, so only when it is needed.
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        processor = BatchSpanProcessor(OTLPSpanExporter(f"{url.rstrip('/')}/v1/traces", timeout=5))
        # When nobody listens, it would write a line for every attempt to send.
        logging.getLogger("opentelemetry").setLevel(logging.CRITICAL)
        logging.getLogger("urllib3").setLevel(logging.WARNING)
    if processor:
        _provider = TracerProvider(resource=Resource({SERVICE_NAME: service}))
        _provider.add_span_processor(processor)


def stop_tracing() -> None:
    """Sends what is left."""
    global _provider
    if _provider:
        _provider.shutdown()
        _provider = None


class Trace:
    """What is known about one piece of work. Does nothing while tracing is off."""

    def __init__(self, span: Span | None) -> None:
        self._span = span
        self._failed = False

    def add(self, **values: Value) -> None:
        """Dots in names are written as two underscores."""
        for name, value in values.items():
            name = name.replace("__", ".")
            if self._span and value is not None and name in ALLOWED_ATTRIBUTES:
                self._span.set_attribute(name, value)

    def rename(self, name: str) -> None:
        if self._span:
            self._span.update_name(name)

    def fail(self, code: str) -> None:
        """The first reason counts: what follows is only its way out."""
        if self._span and not self._failed:
            self._failed = True
            self._span.set_status(Status(StatusCode.ERROR))
            self._span.set_attribute("error_code", code)


@contextmanager
def traced(name: str, *, parent: bool = False, **values: Value) -> Iterator[Trace]:
    """Times a piece of work. With `parent`, everything inside it is listed under it."""
    if _provider is None:
        yield Trace(None)
        return
    above = _parent.get()
    span = _provider.get_tracer("knowledgeos").start_span(
        name, context=trace.set_span_in_context(above) if above else None
    )
    found = Trace(span)
    found.add(**values)
    token = _parent.set(span) if parent else None
    try:
        yield found
    except BaseException as exc:
        # The kind of error only: its message can carry SQL parameters or someone's words.
        found.fail(type(exc).__name__)
        raise
    finally:
        if token:
            _parent.reset(token)
        span.end()
