import logging
import time
from uuid import uuid4

from knowledgeos_common.logging import request_id_var
from knowledgeos_common.tracing import traced
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response

logger = logging.getLogger("app.request")


# Files go straight to storage, so everything sent here is a small piece of JSON.
MAX_BODY_BYTES = 128 * 1024


class BodyLimitMiddleware:
    """Refuses a large body before anything reads it into memory, even without a login."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        body = b""
        more = True
        while more:
            message = await receive()
            if message["type"] != "http.request":  # they left before sending it all
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > MAX_BODY_BYTES:
                response = error_response(413, "request_too_large", "This request is too large")
                response.headers["Connection"] = "close"
                await response(scope, receive, send)
                return
        given = False

        async def replay() -> Message:
            nonlocal given
            if given:
                return await receive()
            given = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)


class RequestContextMiddleware:
    """Gives each request an ID, logs it, and turns unexpected errors into a plain 500.

    Plain ASGI rather than BaseHTTPMiddleware, so streamed responses pass through unbuffered.
    The ID is always ours: a client-supplied one could forge log entries.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = f"req_{uuid4().hex}"
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_with_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Content-Type-Options"] = "nosniff"
                headers.setdefault("Cache-Control", "no-store")
            await send(message)

        try:
            with traced("request", parent=True, request_id=request_id) as trace:
                try:
                    await self.app(scope, receive, send_with_id)
                except Exception as exc:
                    logger.exception("unhandled error", extra={"error_code": "internal_error"})
                    trace.fail(type(exc).__name__)
                    if response_started:
                        raise
                    response = error_response(
                        500, "internal_error", "Something went wrong on our side"
                    )
                    await response(scope, receive, send_with_id)
                finally:
                    # The pattern, not the address, which can hold search words.
                    route = getattr(scope.get("route"), "path", None)
                    trace.rename(f"{scope['method']} {route or 'unknown'}")
                    trace.add(
                        http__request__method=scope["method"],
                        http__route=route,
                        http__response__status_code=status,
                    )
        finally:
            logger.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            request_id_var.reset(token)
