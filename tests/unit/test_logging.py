import json
import logging

import pytest
from knowledgeos_common.logging import JsonFormatter, configure_logging


def test_only_known_fields_are_logged(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    logging.getLogger("x").info("done", extra={"status": 200, "question": "private"})
    entry = json.loads(capsys.readouterr().err)
    assert entry["message"] == "done"
    assert entry["status"] == 200
    assert "question" not in entry


def test_http_client_urls_are_not_logged(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    logging.getLogger("httpx").info("GET https://storage.test/file?signature=secret")
    assert capsys.readouterr().err == ""


def test_a_failed_log_write_does_not_dump_the_exception(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    configure_logging("INFO")

    def broken(*_: object) -> str:
        raise ValueError("cannot format")

    monkeypatch.setattr(JsonFormatter, "format", broken)
    try:
        raise RuntimeError("private text")
    except RuntimeError:
        logging.getLogger("x").exception("failed")
    assert "private text" not in capsys.readouterr().err
