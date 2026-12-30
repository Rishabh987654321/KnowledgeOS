"""Opens the models an answer needs, as chosen in the environment."""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Literal, Self

import httpx
from knowledgeos_common.settings import AppEnv
from pydantic import SecretStr, field_validator, model_validator

from knowledgeos_rag.embeddings import (
    EmbeddingProvider,
    EmbeddingSettings,
    cloudflare_client,
    open_embeddings,
)
from knowledgeos_rag.llm import LLM, ChatCompletions, FakeLLM
from knowledgeos_rag.rerank import CloudflareReranker, FakeReranker, Reranker

LLMName = Literal["fake", "groq", "cloudflare"]


class AnswerSettings(EmbeddingSettings):
    llm_provider: LLMName = "fake"
    llm_fallback_provider: LLMName | None = None
    reranker_provider: Literal["none", "fake", "cloudflare"] = "none"
    groq_api_key: SecretStr | None = None

    @field_validator("llm_fallback_provider", mode="before")
    @classmethod
    def none_means_none(cls, value: object) -> object:
        """An empty variable is ignored, so turning off what .env sets needs a word for it."""
        return None if value == "none" else value

    @model_validator(mode="after")
    def answer_providers_are_usable(self) -> Self:
        chosen = {
            "LLM_PROVIDER": self.llm_provider,
            "LLM_FALLBACK_PROVIDER": self.llm_fallback_provider,
            "RERANKER_PROVIDER": self.reranker_provider,
        }
        needed = {
            "groq": ("groq_api_key",),
            "cloudflare": ("cloudflare_account_id", "cloudflare_api_token"),
        }
        for setting, provider in chosen.items():
            for name in needed.get(provider or "", ()):
                if not getattr(self, name):
                    raise ValueError(f"{name.upper()} is needed with {setting}={provider}")
            if provider == "fake" and self.app_env not in (AppEnv.development, AppEnv.test):
                raise ValueError(f"{setting}=fake is only for development and tests")
        if self.llm_fallback_provider == self.llm_provider:
            raise ValueError("LLM_FALLBACK_PROVIDER must differ from LLM_PROVIDER")
        return self


@dataclass(frozen=True)
class Providers:
    embeddings: EmbeddingProvider
    reranker: Reranker | None
    llms: list[LLM]  # in the order they are tried


@asynccontextmanager
async def open_providers(settings: AnswerSettings) -> AsyncIterator[Providers]:
    async with AsyncExitStack() as stack:
        embeddings = await stack.enter_async_context(open_embeddings(settings))
        cloudflare = None
        account = settings.cloudflare_account_id or ""
        if account and settings.cloudflare_api_token:
            cloudflare = await stack.enter_async_context(cloudflare_client(settings))

        def llm(name: LLMName) -> LLM:
            if name == "fake":
                return FakeLLM()
            if name == "cloudflare":
                assert cloudflare  # noqa: S101 -- checked when settings load
                return ChatCompletions(
                    cloudflare,
                    provider=name,
                    path=f"/client/v4/accounts/{account}/ai/v1/chat/completions",
                    model="@cf/openai/gpt-oss-120b",
                )
            assert groq  # noqa: S101
            return ChatCompletions(
                groq,
                provider=name,
                path="/openai/v1/chat/completions",
                model="openai/gpt-oss-120b",
                options={"include_reasoning": False},
            )

        names = [settings.llm_provider]
        if settings.llm_fallback_provider:
            names.append(settings.llm_fallback_provider)
        groq = None
        if "groq" in names:
            assert settings.groq_api_key  # noqa: S101
            groq = await stack.enter_async_context(
                httpx.AsyncClient(
                    base_url="https://api.groq.com",
                    headers={"Authorization": f"Bearer {settings.groq_api_key.get_secret_value()}"},
                    timeout=httpx.Timeout(30, connect=5),
                )
            )
        reranker: Reranker | None = None
        if settings.reranker_provider == "fake":
            reranker = FakeReranker()
        elif settings.reranker_provider == "cloudflare":
            assert cloudflare  # noqa: S101
            reranker = CloudflareReranker(cloudflare, account)
        yield Providers(embeddings, reranker, [llm(name) for name in names])
