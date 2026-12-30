"""Print the API's OpenAPI schema. Needs no database, network or real settings."""

import json

from app.core.config import ApiSettings
from app.main import create_app
from pydantic import SecretStr

settings = ApiSettings(
    database_url=SecretStr("postgresql+asyncpg://unused:unused@localhost/unused"),
    auth_issuer_url="https://unused.invalid",
    auth_jwks_url="https://unused.invalid",
    supabase_publishable_key="unused",
    s3_endpoint_url="http://unused.invalid",
    s3_access_key_id=SecretStr("unused"),
    s3_secret_access_key=SecretStr("unused"),
    embedding_provider="fake",
    llm_provider="fake",
    llm_fallback_provider=None,
    reranker_provider="none",
)
print(json.dumps(create_app(settings).openapi(), indent=2))
