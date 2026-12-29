from functools import lru_cache
from typing import Self

from knowledgeos_common.settings import AppEnv, CommonSettings, load_settings
from pydantic import SecretStr, model_validator


class ApiSettings(CommonSettings):
    """Storage and provider settings are added in the phase that first needs them."""

    database_url: SecretStr
    auth_issuer_url: str
    auth_jwks_url: str
    auth_audience: str = "authenticated"
    supabase_publishable_key: str
    embedded_worker: bool = False
    scanner_provider: str = "none"

    @model_validator(mode="after")
    def auth_uses_https(self) -> Self:
        if self.app_env in (AppEnv.demo, AppEnv.production):
            for name in ("auth_issuer_url", "auth_jwks_url"):
                if not getattr(self, name).startswith("https://"):
                    raise ValueError(f"{name.upper()} must use https")
        return self

    @model_validator(mode="after")
    def production_is_safe(self) -> Self:
        if self.app_env is AppEnv.production:
            if self.embedded_worker:
                raise ValueError("EMBEDDED_WORKER must be false when APP_ENV=production")
            if self.scanner_provider == "none":
                raise ValueError("SCANNER_PROVIDER must be set when APP_ENV=production")
        return self


@lru_cache
def get_settings() -> ApiSettings:
    return load_settings(ApiSettings)
