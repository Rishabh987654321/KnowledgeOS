from pathlib import Path

import pytest
from knowledgeos_rag.providers import AnswerSettings


def test_the_fallback_in_env_file_can_be_switched_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The browser tests rely on this to never reach a real model."""
    env = tmp_path / ".env"
    env.write_text(
        "APP_ENV=test\nLLM_FALLBACK_PROVIDER=cloudflare\n"
        "CLOUDFLARE_ACCOUNT_ID=a\nCLOUDFLARE_API_TOKEN=b\n"
    )
    monkeypatch.delenv("LLM_FALLBACK_PROVIDER", raising=False)
    load = lambda: AnswerSettings(_env_file=env)  # type: ignore[call-arg]  # noqa: E731
    assert load().llm_fallback_provider == "cloudflare"
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "none")
    assert load().llm_fallback_provider is None
