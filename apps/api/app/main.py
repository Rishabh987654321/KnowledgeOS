import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from knowledgeos_common.logging import configure_logging
from knowledgeos_common.settings import AppEnv, ConfigError, exit_config_error, load_settings
from knowledgeos_common.storage import open_storage
from knowledgeos_common.tracing import configure_tracing, stop_tracing
from knowledgeos_db import create_engine, create_session_factory
from knowledgeos_rag.providers import open_providers
from worker.config import WorkerSettings
from worker.main import run_embedded

from app.api.v1 import (
    account,
    collections,
    contact,
    conversations,
    documents,
    health,
    jobs,
    reports,
    workspace,
)
from app.core.config import ApiSettings, get_settings
from app.core.errors import register_error_handlers
from app.core.identity_provider import SupabaseIdentityProvider
from app.core.middleware import BodyLimitMiddleware, RequestContextMiddleware
from app.core.tokens import TokenVerifier, fetch_keys_from
from app.services.answering import Asker
from app.services.chat import Chat, RunningAnswers


def create_app(settings: ApiSettings | None = None) -> FastAPI:
    try:
        settings = settings or get_settings()
        worker_settings = load_settings(WorkerSettings) if settings.embedded_worker else None
    except ConfigError as exc:
        exit_config_error(exc)
    configure_logging(settings.log_level)
    engine = create_engine(settings.database_url.get_secret_value())
    http = httpx.AsyncClient(timeout=5)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.traces_url:
            configure_tracing("knowledgeos-api", settings.traces_url)
        async with open_storage(settings) as storage, open_providers(settings) as providers:
            app.state.storage = storage
            running = RunningAnswers()
            asker = Asker(app.state.session_factory, providers, settings)
            app.state.chat = Chat(asker, running)
            worker = asyncio.create_task(run_embedded(worker_settings)) if worker_settings else None
            yield
            await running.stop()  # before the database closes, so that they can be saved
            if worker:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
        await http.aclose()
        await engine.dispose()
        if settings.traces_url:
            await asyncio.to_thread(stop_tracing)  # waits for the network

    docs_enabled = settings.app_env in (AppEnv.development, AppEnv.test)
    app = FastAPI(
        title="KnowledgeOS API",
        lifespan=lifespan,
        openapi_url="/api/v1/openapi.json" if docs_enabled else None,
        docs_url="/api/v1/docs" if docs_enabled else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.token_verifier = TokenVerifier(
        fetch_keys_from(http, settings.auth_jwks_url),
        issuer=settings.auth_issuer_url,
        audience=settings.auth_audience,
    )
    app.state.identity_provider = SupabaseIdentityProvider(
        http,
        issuer=settings.auth_issuer_url,
        publishable_key=settings.supabase_publishable_key,
    )
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(RequestContextMiddleware)  # added last, so it runs first
    register_error_handlers(app)
    for router in (
        health.router,
        contact.router,
        account.router,
        workspace.router,
        collections.router,
        documents.router,
        jobs.router,
        conversations.router,
        reports.router,
    ):
        app.include_router(router, prefix="/api/v1")
    return app
