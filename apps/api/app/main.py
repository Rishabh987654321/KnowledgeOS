from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from knowledgeos_common.logging import configure_logging
from knowledgeos_common.settings import AppEnv, ConfigError, exit_config_error
from knowledgeos_db import create_engine, create_session_factory

from app.api.v1 import health
from app.core.config import ApiSettings, get_settings
from app.core.errors import register_error_handlers
from app.core.middleware import RequestContextMiddleware


def create_app(settings: ApiSettings | None = None) -> FastAPI:
    try:
        settings = settings or get_settings()
    except ConfigError as exc:
        exit_config_error(exc)
    configure_logging(settings.log_level)
    engine = create_engine(settings.database_url.get_secret_value())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    docs_enabled = settings.app_env in (AppEnv.development, AppEnv.test)
    app = FastAPI(
        title="KnowledgeOS API",
        lifespan=lifespan,
        openapi_url="/api/v1/openapi.json" if docs_enabled else None,
        docs_url="/api/v1/docs" if docs_enabled else None,
        redoc_url=None,
    )
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    app.include_router(health.router, prefix="/api/v1")
    return app
