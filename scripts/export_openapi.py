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
)
print(json.dumps(create_app(settings).openapi(), indent=2))
