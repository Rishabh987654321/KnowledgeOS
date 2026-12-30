from pathlib import Path

import pytest
from app.core.config import ApiSettings
from knowledgeos_common.settings import ConfigError, load_settings

URL = "postgresql+asyncpg://app:hunter2@localhost/db"
AUTH = {
    "AUTH_ISSUER_URL": "https://auth.test/auth/v1",
    "AUTH_JWKS_URL": "https://auth.test/auth/v1/jwks.json",
    "SUPABASE_PUBLISHABLE_KEY": "publishable",
    "S3_ENDPOINT_URL": "https://storage.test",
    "S3_ACCESS_KEY_ID": "id",
    "S3_SECRET_ACCESS_KEY": "secret",
}
NAMES = ("APP_ENV", "LOG_LEVEL", "DATABASE_URL", "EMBEDDED_WORKER", "SCANNER_PROVIDER")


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


@pytest.mark.parametrize(
    ("embedded", "scanner", "problem"),
    [("true", "clamav", "EMBEDDED_WORKER"), ("false", "none", "SCANNER_PROVIDER")],
)
def test_production_refuses_unsafe_settings(
    monkeypatch: pytest.MonkeyPatch, embedded: str, scanner: str, problem: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("EMBEDDED_WORKER", embedded)
    monkeypatch.setenv("SCANNER_PROVIDER", scanner)
    monkeypatch.setenv("APP_ENV", "demo")
    load_settings(ApiSettings)
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ConfigError, match=problem):
        load_settings(ApiSettings)


def test_production_accepts_safe_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SCANNER_PROVIDER", "clamav")
    assert "hunter2" not in repr(load_settings(ApiSettings))


@pytest.mark.parametrize("name", ["AUTH_ISSUER_URL", "AUTH_JWKS_URL"])
def test_hosted_auth_must_use_https(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv(name, "http://auth.test/auth/v1")
    load_settings(ApiSettings)
    monkeypatch.setenv("APP_ENV", "demo")
    with pytest.raises(ConfigError, match=f"{name} must use https"):
        load_settings(ApiSettings)
