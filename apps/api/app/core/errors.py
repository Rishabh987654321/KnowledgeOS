"""Every error leaves the API in the one shape defined in docs/Api.md."""

import logging
from collections.abc import Mapping

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from knowledgeos_common.logging import request_id_var
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

from app.schemas.errors import ErrorBody, ErrorResponse

logger = logging.getLogger("app.errors")

HTTP_CODES = {401: "unauthenticated", 404: "not_found", 405: "method_not_allowed"}


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        details: dict[str, object] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}
        self.headers = headers


def error_response(
    status: int,
    code: str,
    message: str,
    *,
    details: dict[str, object] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            request_id=request_id_var.get() or "",
            details=details or {},
        )
    )
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


async def handle_api_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)  # noqa: S101
    return error_response(
        exc.status, exc.code, exc.message, details=exc.details, headers=exc.headers
    )


async def handle_validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    # Leave out the submitted values: they can be private and end up in client logs.
    fields = [
        {"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()
    ]
    return error_response(
        422, "validation_error", "Some fields are not valid", details={"fields": fields}
    )


async def handle_http_exception(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)  # noqa: S101
    code = HTTP_CODES.get(exc.status_code, "request_failed")
    return error_response(exc.status_code, code, str(exc.detail), headers=exc.headers)


async def handle_database_error(_: Request, exc: Exception) -> JSONResponse:
    """Unreachable is worth trying again, so it is told apart from a mistake of ours."""
    if isinstance(exc, DBAPIError) and not (
        exc.connection_invalidated or isinstance(exc, OperationalError | InterfaceError)
    ):
        raise exc
    logger.warning("database not reachable", extra={"error_type": type(exc).__name__})
    return error_response(
        503,
        "database_unavailable",
        "The service can't be reached right now. Try again in a moment.",
        headers={"Retry-After": "5"},
    )


def register_error_handlers(app: FastAPI) -> None:
    for unreachable in (DBAPIError, PoolTimeoutError, ConnectionError, TimeoutError):
        app.add_exception_handler(unreachable, handle_database_error)
    app.add_exception_handler(ApiError, handle_api_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(HTTPException, handle_http_exception)
