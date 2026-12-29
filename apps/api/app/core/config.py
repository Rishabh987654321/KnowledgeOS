from functools import lru_cache
from typing import Self

from knowledgeos_common.settings import AppEnv, CommonSettings, load_settings
from pydantic import SecretStr, model_validator


class ApiSettings(CommonSettings):
    """Auth, storage and provider settings are added in the phase that first needs them."""

    database_url: SecretStr
    embedded_worker: bool = False
    scanner_provider: str = "none"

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
