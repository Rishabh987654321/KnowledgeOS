"""Locally signed tokens and an API client, so tests need no network and no keys."""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import httpx
import jwt
from app.core.config import ApiSettings
from app.core.tokens import TokenVerifier
from app.main import create_app
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from pydantic import SecretStr

ISSUER = "https://auth.test/auth/v1"
AUDIENCE = "authenticated"
KEY_ID = "test-key"
SIGNING_KEY = ec.generate_private_key(ec.SECP256R1())


def public_jwk(key: ec.EllipticCurvePrivateKey, key_id: str) -> dict[str, Any]:
    jwk: dict[str, Any] = jwt.algorithms.ECAlgorithm.to_jwk(key.public_key(), as_dict=True)
    return {**jwk, "kid": key_id, "alg": "ES256", "use": "sig"}


def claims(email: str, **changes: Any) -> dict[str, Any]:
    now = int(time.time())
    return {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": f"subject-{email}",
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

    async def confirmed_email(self, access_token: str) -> str | None:
        email: str = jwt.decode(access_token, options={"verify_signature": False})["email"]
        return None if email in self.unconfirmed else email


def api_settings(database_url: str) -> ApiSettings:
    return ApiSettings(
        database_url=SecretStr(database_url),
        auth_issuer_url=ISSUER,
        auth_jwks_url=f"{ISSUER}/.well-known/jwks.json",
        supabase_publishable_key="publishable-test-key",
    )


def create_test_app(database_url: str) -> FastAPI:
    app = create_app(api_settings(database_url))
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


def unique_email() -> str:
    return f"{uuid4().hex}@people.test"
