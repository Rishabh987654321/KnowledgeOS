from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager

import httpx
import pytest
from app.core.config import ApiSettings
from app.main import create_app
from fastapi import FastAPI
from pydantic import BaseModel, SecretStr

UNREACHABLE = "postgresql+asyncpg://knowledgeos_app:hunter2@127.0.0.1:1/knowledgeos"


@asynccontextmanager
async def client_for(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        yield client


@pytest.fixture
def app(migrated: dict[str, str]) -> Iterator[FastAPI]:
    yield create_app(ApiSettings(database_url=SecretStr(migrated["DATABASE_URL"])))


@pytest.fixture
def offline_app() -> FastAPI:
    return create_app(ApiSettings(database_url=SecretStr(UNREACHABLE)))


async def test_live_and_ready(app: FastAPI) -> None:
    async with client_for(app) as client:
        for path in ("live", "ready"):
            response = await client.get(f"/api/v1/health/{path}")
            assert response.status_code == 200
            assert response.json() == {"status": "ok"}
            assert response.headers["x-request-id"].startswith("req_")


async def test_database_down(offline_app: FastAPI) -> None:
    async with client_for(offline_app) as client:
        assert (await client.get("/api/v1/health/live")).status_code == 200
        response = await client.get("/api/v1/health/ready")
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
        response = await client.get("/api/v1/nope", headers={"X-Request-ID": "forged"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"] != "forged"


class Body(BaseModel):
    count: int


async def test_errors_never_reveal_input_or_internals(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Built here, not in a fixture: logging must attach to the stderr this test captures.
    offline_app = create_app(ApiSettings(database_url=SecretStr(UNREACHABLE)))

    @offline_app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret document text")

    @offline_app.post("/body")
    async def body(_: Body) -> None: ...

    async with client_for(offline_app) as client:
        crashed = await client.get("/boom?q=private-question")
        invalid = await client.post("/body", json={"count": "secret document text"})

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
