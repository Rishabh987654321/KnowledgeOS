from functools import lru_cache
from typing import Self

from knowledgeos_common.scanner import ScannerSettings
from knowledgeos_common.settings import AppEnv, load_settings
from knowledgeos_common.storage import StorageSettings
from pydantic import Field, SecretStr, model_validator


class ApiSettings(StorageSettings, ScannerSettings):
    """Provider settings are added in the phase that first needs them."""

    database_url: SecretStr
    auth_issuer_url: str
    auth_jwks_url: str
    auth_audience: str = "authenticated"
    supabase_publishable_key: str
    embedded_worker: bool = False
    max_upload_size_mb: int = Field(default=10, ge=1, le=100)
    max_documents_per_tenant: int = Field(default=20, ge=1)

    @model_validator(mode="after")
    def hosted_services_use_https(self) -> Self:
        if self.app_env in (AppEnv.demo, AppEnv.production):
            for name in ("auth_issuer_url", "auth_jwks_url", "s3_endpoint_url"):
                if not getattr(self, name).startswith("https://"):
                    raise ValueError(f"{name.upper()} must use https")
        return self

    @model_validator(mode="after")
    def production_is_safe(self) -> Self:
        if self.app_env is AppEnv.production and self.embedded_worker:
            raise ValueError("EMBEDDED_WORKER must be false when APP_ENV=production")
        return self


@lru_cache
def get_settings() -> ApiSettings:
    return load_settings(ApiSettings)
