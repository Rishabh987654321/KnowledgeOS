from collections.abc import Iterator

import pytest
from app.main import create_app
from fastapi import FastAPI
from pydantic import BaseModel
from support import api_settings, client_for

UNREACHABLE = "postgresql+asyncpg://knowledgeos_app:hunter2@127.0.0.1:1/knowledgeos"


@pytest.fixture
def app(migrated: dict[str, str]) -> Iterator[FastAPI]:
    yield create_app(api_settings(migrated["DATABASE_URL"]))


@pytest.fixture
def offline_app() -> FastAPI:
    return create_app(api_settings(UNREACHABLE))


async def test_live_and_ready(app: FastAPI) -> None:
    async with client_for(app) as client:
        for path in ("live", "ready"):
            response = await client.get(f"/health/{path}")
            assert response.status_code == 200
            assert response.json() == {"status": "ok"}
            assert response.headers["x-request-id"].startswith("req_")


async def test_database_down(offline_app: FastAPI) -> None:
    async with client_for(offline_app) as client:
        assert (await client.get("/health/live")).status_code == 200
        response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"
    assert response.json() == {
        "error": {
            "code": "not_ready",
            "message": "The service is not ready yet",
            "request_id": response.headers["x-request-id"],
            "details": {},
        }
    }


async def test_unknown_path_uses_the_error_format(offline_app: FastAPI) -> None:
    async with client_for(offline_app) as client:
        response = await client.get("/nope", headers={"X-Request-ID": "forged"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"] != "forged"


class Body(BaseModel):
    count: int


async def test_errors_never_reveal_input_or_internals(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Built here, not in a fixture: logging must attach to the stderr this test captures.
    offline_app = create_app(api_settings(UNREACHABLE))

    @offline_app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret document text")

    @offline_app.post("/body")
    async def body(_: Body) -> None: ...

    async with client_for(offline_app) as client:
        crashed = await client.get("http://test/boom?q=private-question")
        invalid = await client.post("http://test/body", json={"count": "secret document text"})

    assert crashed.status_code == 500
    assert crashed.json()["error"]["code"] == "internal_error"
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"
    assert invalid.json()["error"]["details"]["fields"][0]["field"] == "body.count"
    logs = capsys.readouterr().err
    assert '"error_type": "RuntimeError"' in logs
    assert crashed.headers["x-request-id"] in logs
    for output in (crashed.text, invalid.text, logs):
        assert "secret document text" not in output
        assert "private-question" not in output
