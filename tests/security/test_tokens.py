import base64
import json
import time
from typing import Any

import httpx
import jwt
import pytest
from app.core.errors import ApiError
from app.core.identity_provider import SupabaseIdentityProvider
from app.core.tokens import InvalidTokenError, TokenVerifier
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from support import AUDIENCE, ISSUER, KEY_ID, SIGNING_KEY, claims, local_keys, public_jwk, token

EMAIL = "a@people.test"
PUBLIC_PEM = SIGNING_KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
)


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unsigned() -> str:
    header = b64(json.dumps({"alg": "none", "kid": KEY_ID}).encode())
    return f"{header}.{b64(json.dumps(claims(EMAIL)).encode())}."


def tampered() -> str:
    header, _, signature = token(EMAIL).split(".")
    payload = b64(json.dumps(claims("victim@people.test")).encode())
    return f"{header}.{payload}.{signature}"


def signed_with_public_key() -> str:
    """The classic trick: use the public key as if it were a shared secret."""
    import hashlib
    import hmac

    header = b64(json.dumps({"alg": "HS256", "kid": KEY_ID}).encode())
    body = f"{header}.{b64(json.dumps(claims(EMAIL)).encode())}"
    return f"{body}.{b64(hmac.new(PUBLIC_PEM, body.encode(), hashlib.sha256).digest())}"


def without(name: str) -> str:
    content = claims(EMAIL)
    del content[name]
    return jwt.encode(content, SIGNING_KEY, algorithm="ES256", headers={"kid": KEY_ID})


BAD_TOKENS = {
    "expired": token(EMAIL, exp=int(time.time()) - 60),
    "wrong issuer": token(EMAIL, iss="https://evil.test/auth/v1"),
    "wrong audience": token(EMAIL, aud="anon"),
    "unsigned": unsigned(),
    "tampered": tampered(),
    "public key as secret": signed_with_public_key(),
    "another key, our key id": jwt.encode(
        claims(EMAIL),
        ec.generate_private_key(ec.SECP256R1()),
        algorithm="ES256",
        headers={"kid": KEY_ID},
    ),
    "unknown key id": jwt.encode(
        claims(EMAIL), SIGNING_KEY, algorithm="ES256", headers={"kid": "nope"}
    ),
    "no key id": jwt.encode(claims(EMAIL), SIGNING_KEY, algorithm="ES256"),
    "no expiry": without("exp"),
    "no subject": without("sub"),
    "no email": without("email"),
    "anonymous user": token(EMAIL, is_anonymous=True),
    "not a token": "garbage",
}


@pytest.mark.parametrize("bad", BAD_TOKENS.values(), ids=BAD_TOKENS.keys())
async def test_bad_tokens_are_401(api: httpx.AsyncClient, bad: str) -> None:
    response = await api.get("/auth/me", headers={"Authorization": f"Bearer {bad}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


# Named one by one, so that a new route can't become public by accident.
PUBLIC = {"/api/v1/health/live", "/api/v1/health/ready", "/api/v1/contact"}


async def test_every_route_except_the_public_ones_needs_a_token(api: httpx.AsyncClient) -> None:
    schema = (await api.get("http://test/api/v1/openapi.json")).json()
    checked = 0
    for path, methods in schema["paths"].items():
        if path in PUBLIC:
            continue
        for method in methods:
            url = "http://test" + path.replace("{", "").replace("}", "")
            response = await api.request(method, url, json={})
            assert response.status_code == 401, (method, path, response.status_code)
            checked += 1
    assert checked >= 14  # guards against an empty loop


async def test_a_good_token_works(api: httpx.AsyncClient) -> None:
    response = await api.get("/auth/me", headers={"Authorization": f"Bearer {token(EMAIL)}"})
    assert response.status_code == 200
    assert response.json()["email"] == EMAIL


async def test_keys_rotate_without_hammering_the_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = 1000.0
    monkeypatch.setattr("app.core.tokens.time.monotonic", lambda: clock)
    new_key = ec.generate_private_key(ec.SECP256R1())
    published = [public_jwk(SIGNING_KEY, KEY_ID)]
    fetches = 0

    async def fetch() -> dict[str, Any]:
        nonlocal fetches
        fetches += 1
        return {"keys": list(published)}

    verifier = TokenVerifier(fetch, issuer=ISSUER, audience=AUDIENCE)
    await verifier.verify(token(EMAIL))
    await verifier.verify(token(EMAIL))
    assert fetches == 1

    rotated = jwt.encode(claims(EMAIL), new_key, algorithm="ES256", headers={"kid": "new"})
    for _ in range(5):
        with pytest.raises(InvalidTokenError):
            await verifier.verify(rotated)
    assert fetches == 1

    published[:] = [public_jwk(new_key, "new")]
    clock += 11
    assert (await verifier.verify(rotated)).email == EMAIL
    assert fetches == 2
    with pytest.raises(InvalidTokenError):  # the old key was withdrawn
        await verifier.verify(token(EMAIL))


async def test_provider_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = 1000.0
    monkeypatch.setattr("app.core.tokens.time.monotonic", lambda: clock)
    down = True

    async def fetch() -> dict[str, Any]:
        if down:
            raise httpx.ConnectError("down")
        return await local_keys()

    verifier = TokenVerifier(fetch, issuer=ISSUER, audience=AUDIENCE)
    with pytest.raises(ApiError) as error:
        await verifier.verify(token(EMAIL))
    assert error.value.status == 503

    down, clock = False, clock + 11
    await verifier.verify(token(EMAIL))
    down, clock = True, clock + 700
    assert (await verifier.verify(token(EMAIL))).email == EMAIL


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"email": "A@People.test", "email_confirmed_at": "2026-01-01T00:00:00Z"}, EMAIL),
        ({"email": EMAIL, "email_confirmed_at": None}, None),
        ({"email": EMAIL, "user_metadata": {"email_verified": True}}, None),
    ],
    ids=["confirmed", "unconfirmed", "claimed only in editable profile data"],
)
async def test_confirmed_email_comes_from_the_auth_server(
    body: dict[str, Any], expected: str | None
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == f"{ISSUER}/user"
        assert request.headers["apikey"] == "key"
        return httpx.Response(200, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        provider = SupabaseIdentityProvider(client, issuer=ISSUER, publishable_key="key")
        assert await provider.confirmed_email("token") == expected
