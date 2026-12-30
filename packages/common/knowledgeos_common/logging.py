"""JSON logs. Log IDs, counts and error codes only: never document text, prompts or secrets."""

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# Extra fields that may be logged. Anything else passed in `extra` is dropped.
ALLOWED_FIELDS = (
    "method",
    "path",
    "status",
    "duration_ms",
    "error_code",
    "error_type",
    "service",
    "count",
    "job_id",
    "stage",
    "attempt",
    "provider",
    "input_tokens",
    "output_tokens",
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if request_id := request_id_var.get():
            entry["request_id"] = request_id
        for field in ALLOWED_FIELDS:
            if field in record.__dict__:
                entry[field] = record.__dict__[field]
        if record.exc_info and record.exc_info[1]:
            # Exception messages can carry SQL parameters or user text, so log where, not what.
            exc = record.exc_info[1]
            entry["error_type"] = type(exc).__name__
            frames = []
            tb = exc.__traceback__
            while tb:
                code = tb.tb_frame.f_code
                frames.append(f"{code.co_filename}:{tb.tb_lineno} {code.co_name}")
                tb = tb.tb_next
            entry["trace"] = frames[-12:]
        return json.dumps(entry, default=str)


def configure_logging(level: str) -> None:
    # Otherwise a failed log write dumps the raw traceback, exception text included, to stderr.
    logging.raiseExceptions = False
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    # Requests are logged by our own middleware, without query strings.
    access = logging.getLogger("uvicorn.access")
    access.handlers = []
    access.propagate = False
    # HTTP clients log full URLs at INFO, which would include signed links and queries.
    for name in ("httpx", "httpcore", "aiobotocore", "botocore"):
        logging.getLogger(name).setLevel(logging.WARNING)
