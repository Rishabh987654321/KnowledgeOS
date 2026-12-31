"""Locally signed tokens and an API client, so tests need no network and no keys."""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid4, uuid5

import httpx
import jwt
from app.core.config import ApiSettings
from app.core.tokens import TokenVerifier
from app.main import create_app
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from knowledgeos_common.settings import AppEnv
from knowledgeos_common.storage import StorageSettings
from pydantic import SecretStr

ROOT = Path(__file__).resolve().parent.parent
ISSUER = "https://auth.test/auth/v1"
AUDIENCE = "authenticated"
KEY_ID = "test-key"
SIGNING_KEY = ec.generate_private_key(ec.SECP256R1())


def public_jwk(key: ec.EllipticCurvePrivateKey, key_id: str) -> dict[str, Any]:
    jwk: dict[str, Any] = jwt.algorithms.ECAlgorithm.to_jwk(key.public_key(), as_dict=True)
    return {**jwk, "kid": key_id, "alg": "ES256", "use": "sig"}


def subject(email: str) -> str:
    """Says nothing about the person, like a real one."""
    return str(uuid5(NAMESPACE_URL, email))


def claims(email: str, **changes: Any) -> dict[str, Any]:
    now = int(time.time())
    return {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": subject(email),
        "email": email,
        "iat": now,
        "exp": now + 3600,
        **changes,
    }


def token(email: str, **changes: Any) -> str:
    return jwt.encode(
        claims(email, **changes), SIGNING_KEY, algorithm="ES256", headers={"kid": KEY_ID}
    )


async def local_keys() -> dict[str, Any]:
    return {"keys": [public_jwk(SIGNING_KEY, KEY_ID)]}


class FakeIdentityProvider:
    """Every address in the token counts as confirmed unless a test says otherwise."""

    def __init__(self) -> None:
        self.unconfirmed: set[str] = set()
        self.deleted: list[str] = []
        self.can_delete = True

    async def confirmed_email(self, access_token: str) -> str | None:
        email: str = jwt.decode(access_token, options={"verify_signature": False})["email"]
        return None if email in self.unconfirmed else email

    async def delete_login(self, access_token: str) -> bool:
        claims = jwt.decode(access_token, options={"verify_signature": False})
        if self.can_delete:
            self.deleted.append(claims["email"])
        return self.can_delete


TEST_BUCKET = "knowledgeos-test"
MAX_DOCUMENTS = 5


def storage_settings() -> StorageSettings:
    """The local container, but always the test bucket."""
    settings = StorageSettings(_env_file=ROOT / ".env")  # type: ignore[call-arg]
    assert urlsplit(settings.s3_endpoint_url).hostname in ("localhost", "127.0.0.1")
    return settings.model_copy(update={"s3_bucket": TEST_BUCKET})


def api_settings(database_url: str) -> ApiSettings:
    storage = storage_settings()
    return ApiSettings(
        s3_endpoint_url=storage.s3_endpoint_url,
        s3_bucket=storage.s3_bucket,
        s3_access_key_id=storage.s3_access_key_id,
        s3_secret_access_key=storage.s3_secret_access_key,
        # Named here so that a developer's .env can never make tests use a real provider.
        app_env=AppEnv.test,
        embedding_provider="fake",
        llm_provider="fake",
        llm_fallback_provider=None,
        reranker_provider="fake",
        max_upload_size_mb=1,
        max_documents_per_tenant=MAX_DOCUMENTS,
        database_url=SecretStr(database_url),
        auth_issuer_url=ISSUER,
        auth_jwks_url=f"{ISSUER}/.well-known/jwks.json",
        supabase_publishable_key="publishable-test-key",
    )


def create_test_app(database_url: str, *, embedded_worker: bool = False) -> FastAPI:
    settings = api_settings(database_url)
    app = create_app(settings.model_copy(update={"embedded_worker": embedded_worker}))
    app.state.token_verifier = TokenVerifier(local_keys, issuer=ISSUER, audience=AUDIENCE)
    app.state.identity_provider = FakeIdentityProvider()
    return app


@asynccontextmanager
async def client_for(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://test/api/v1") as client,
    ):
        yield client


class Person:
    """Someone signed in, making API calls."""

    def __init__(self, client: httpx.AsyncClient, email: str) -> None:
        self.client = client
        self.email = email
        self.headers = {"Authorization": f"Bearer {token(email)}"}

    async def call(
        self, method: str, path: str, *, expect: int | None = None, **kwargs: Any
    ) -> httpx.Response:
        response = await self.client.request(method, path, headers=self.headers, **kwargs)
        if expect is not None:
            assert response.status_code == expect, (method, path, response.text)
        return response

    async def id(self) -> str:
        user_id: str = (await self.call("GET", "/auth/me", expect=200)).json()["id"]
        return user_id


class Org:
    """An organization with one person in each role."""

    def __init__(self, slug: str, people: dict[str, Person]) -> None:
        self.slug = slug
        self.path = f"/orgs/{slug}"
        self.people = people

    def __getitem__(self, role: str) -> Person:
        return self.people[role]


async def join(org_path: str, admin: Person, person: Person, role: str) -> None:
    invited = await admin.call(
        "POST", f"{org_path}/invitations", json={"email": person.email, "role": role}, expect=201
    )
    await person.call(
        "POST", "/invitations/accept", json={"token": invited.json()["token"]}, expect=200
    )


async def create_org(client: httpx.AsyncClient, slug: str) -> Org:
    people = {
        role: Person(client, f"{role}@{slug}.test")
        for role in ("owner", "admin", "member", "viewer")
    }
    await people["owner"].call("POST", "/orgs", json={"name": slug, "slug": slug}, expect=201)
    org = Org(slug, people)
    for role in ("admin", "member", "viewer"):
        await join(org.path, people["owner"], people[role], role)
    return org


PDF = b"%PDF-1.7\nhello"


async def create_collection(org: Org, role: str = "member", **body: Any) -> str:
    created = await org[role].call(
        "POST", f"{org.path}/collections", json={"name": uuid4().hex, **body}, expect=201
    )
    collection_id: str = created.json()["id"]
    return collection_id


async def start_upload(
    org: Org,
    person: Person,
    collection_id: str,
    *,
    filename: str = "report.pdf",
    size: int = len(PDF),
    expect: int = 201,
) -> dict[str, Any]:
    response = await person.call(
        "POST",
        f"{org.path}/documents/uploads",
        json={"collection_id": collection_id, "filename": filename, "size_bytes": size},
        expect=expect,
    )
    body: dict[str, Any] = response.json()
    return body


async def put_file(upload: dict[str, Any], content: bytes) -> int:
    """What the browser does: straight to storage, not through the API."""
    async with httpx.AsyncClient() as browser:
        response = await browser.put(
            upload["upload_url"], content=content, headers=upload["headers"]
        )
    return response.status_code


async def complete(
    org: Org, person: Person, upload: dict[str, Any], expect: int = 200
) -> dict[str, Any]:
    response = await person.call(
        "POST", f"{org.path}/documents/uploads/{upload['version_id']}/complete", expect=expect
    )
    body: dict[str, Any] = response.json()
    return body


async def upload_document(
    org: Org,
    person: Person,
    collection_id: str,
    *,
    filename: str = "report.pdf",
    content: bytes = PDF,
) -> dict[str, Any]:
    upload = await start_upload(org, person, collection_id, filename=filename, size=len(content))
    assert await put_file(upload, content) == 200
    await complete(org, person, upload)
    return upload


def unique_email() -> str:
    return f"{uuid4().hex}@people.test"
