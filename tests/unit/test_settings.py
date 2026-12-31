import re
from pathlib import Path

import pytest
from app.core.config import ApiSettings
from knowledgeos_common.settings import AppEnv, CommonSettings, ConfigError, load_settings
from worker.config import WorkerSettings

URL = "postgresql+asyncpg://app:hunter2@localhost/db"
AUTH = {
    "AUTH_ISSUER_URL": "https://auth.test/auth/v1",
    "AUTH_JWKS_URL": "https://auth.test/auth/v1/jwks.json",
    "SUPABASE_PUBLISHABLE_KEY": "publishable",
    "S3_ENDPOINT_URL": "https://storage.test",
    "S3_ACCESS_KEY_ID": "id",
    "S3_SECRET_ACCESS_KEY": "secret",
    "EMBEDDING_PROVIDER": "cloudflare",
    "CLOUDFLARE_ACCOUNT_ID": "account",
    "CLOUDFLARE_API_TOKEN": "hunter2",
    "LLM_PROVIDER": "groq",
    "GROQ_API_KEY": "hunter2",
}
NAMES = (
    "APP_ENV",
    "LOG_LEVEL",
    "DATABASE_URL",
    "EMBEDDED_WORKER",
    "SCANNER_PROVIDER",
    "LLM_FALLBACK_PROVIDER",
    "RERANKER_PROVIDER",
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)  # away from the developer's .env
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    for name, value in AUTH.items():
        monkeypatch.setenv(name, value)


@pytest.mark.parametrize("value", [None, ""])
def test_missing_variable_is_named(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    if value is not None:
        monkeypatch.setenv("DATABASE_URL", value)
    with pytest.raises(ConfigError, match="DATABASE_URL is missing"):
        load_settings(ApiSettings)


def test_error_names_the_variable_but_not_its_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("APP_ENV", "hunter2")
    with pytest.raises(ConfigError, match="APP_ENV") as error:
        load_settings(ApiSettings)
    assert "hunter2" not in str(error.value)


@pytest.mark.parametrize("settings", [ApiSettings, WorkerSettings])
def test_production_cannot_start_without_a_working_scanner(
    monkeypatch: pytest.MonkeyPatch, settings: type[CommonSettings]
) -> None:
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("WORKER_DATABASE_URL", URL)
    monkeypatch.setenv("APP_ENV", "demo")
    assert "hunter2" not in repr(load_settings(settings))
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ConfigError, match="SCANNER_PROVIDER must be set"):
        load_settings(settings)
    # Naming a scanner that isn't built must not count as having one, anywhere.
    monkeypatch.setenv("SCANNER_PROVIDER", "clamav")
    for environment in ("production", "demo", "development"):
        monkeypatch.setenv("APP_ENV", environment)
        with pytest.raises(ConfigError, match="isn't built yet"):
            load_settings(settings)


def test_production_refuses_an_embedded_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("EMBEDDED_WORKER", "true")
    settings = load_settings(ApiSettings)
    # Checked on its own, because the missing scanner is reported first.
    unsafe = settings.model_copy(update={"app_env": AppEnv.production})
    with pytest.raises(ValueError, match="EMBEDDED_WORKER"):
        unsafe.production_is_safe()


@pytest.mark.parametrize("name", ["AUTH_ISSUER_URL", "AUTH_JWKS_URL"])
def test_hosted_auth_must_use_https(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv(name, "http://auth.test/auth/v1")
    load_settings(ApiSettings)
    monkeypatch.setenv("APP_ENV", "demo")
    with pytest.raises(ConfigError, match=f"{name} must use https"):
        load_settings(ApiSettings)


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"GROQ_API_KEY": ""}, "GROQ_API_KEY is needed with LLM_PROVIDER=groq"),
        ({"LLM_FALLBACK_PROVIDER": "groq"}, "must differ"),
        ({"LLM_PROVIDER": "fake"}, "LLM_PROVIDER=fake is only for"),
        ({"LLM_FALLBACK_PROVIDER": "fake"}, "LLM_FALLBACK_PROVIDER=fake is only for"),
        ({"RERANKER_PROVIDER": "fake"}, "RERANKER_PROVIDER=fake is only for"),
    ],
)
def test_answer_models_must_be_usable(
    monkeypatch: pytest.MonkeyPatch, changes: dict[str, str], problem: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("APP_ENV", "demo")
    load_settings(ApiSettings)
    for name, value in changes.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ConfigError, match=problem) as error:
        load_settings(ApiSettings)
    assert "hunter2" not in str(error.value)


def test_the_files_for_hosting_name_every_setting_they_need(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A setting that is missing from render.yaml would only show up when deploying."""
    blueprint = (Path(__file__).resolve().parents[2] / "render.yaml").read_text()
    api, _ = blueprint.split("name: knowledgeos-web")
    given = dict(re.findall(r'key: (\w+), value: "?([^" }]+)', api))
    asked = re.findall(r"key: (\w+), sync: false", api)
    for name in {*NAMES, *AUTH, "WORKER_DATABASE_URL"}:
        monkeypatch.delenv(name, raising=False)
    for name in asked:
        monkeypatch.setenv(name, URL if name.endswith("DATABASE_URL") else "https://hosted.test")
    for name, value in given.items():
        monkeypatch.setenv(name, value)
    settings = load_settings(ApiSettings)
    assert settings.app_env is AppEnv.demo
    assert settings.embedded_worker
    assert load_settings(WorkerSettings).parser_memory_mb < 300  # of the server's 512
    # Whoever adds a secret here must not write it into the file.
    assert not {name for name in given if name.endswith(("_KEY", "_TOKEN", "_URL"))}
