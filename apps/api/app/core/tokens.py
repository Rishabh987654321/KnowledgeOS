"""Checks access tokens locally against the auth provider's public keys."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
import jwt

from app.core.errors import ApiError

logger = logging.getLogger("app.auth")

ALGORITHMS = ["ES256", "RS256"]
KEYS_FRESH_FOR = 600.0
# Tokens with made-up key IDs must not make us hammer the auth provider.
MIN_REFETCH_INTERVAL = 10.0

FetchKeys = Callable[[], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class Identity:
    subject: str
    email: str
    issued_at: datetime | None = None


class InvalidTokenError(Exception):
    """Says nothing about why, so callers can't leak it."""


def fetch_keys_from(client: httpx.AsyncClient, url: str) -> FetchKeys:
    async def fetch() -> dict[str, Any]:
        response = await client.get(url)
        response.raise_for_status()
        keys: dict[str, Any] = response.json()
        return keys

    return fetch


class TokenVerifier:
    def __init__(self, fetch_keys: FetchKeys, *, issuer: str, audience: str) -> None:
        self._fetch_keys = fetch_keys
        self._issuer = issuer
        self._audience = audience
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at = -float("inf")
        self._attempted_at = -float("inf")
        self._lock = asyncio.Lock()

    async def verify(self, token: str) -> Identity:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise InvalidTokenError from exc
        key_id = header.get("kid")
        if header.get("alg") not in ALGORITHMS or not isinstance(key_id, str):
            raise InvalidTokenError
        key = await self._key(key_id)
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=ALGORITHMS,
                issuer=self._issuer,
                audience=self._audience,
                leeway=5,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidTokenError from exc
        subject, email = claims.get("sub"), claims.get("email")
        if not subject or not isinstance(email, str) or not email or claims.get("is_anonymous"):
            raise InvalidTokenError
        issued_at = claims.get("iat")
        return Identity(
            subject=subject,
            email=email.strip().lower(),
            issued_at=datetime.fromtimestamp(issued_at, UTC) if issued_at else None,
        )

    async def _key(self, key_id: str) -> jwt.PyJWK:
        if key_id not in self._keys or time.monotonic() - self._fetched_at > KEYS_FRESH_FOR:
            async with self._lock:
                now = time.monotonic()
                stale = key_id not in self._keys or now - self._fetched_at > KEYS_FRESH_FOR
                if stale and now - self._attempted_at > MIN_REFETCH_INTERVAL:
                    self._attempted_at = now
                    await self._refresh()
        if key := self._keys.get(key_id):
            return key
        if not self._keys:
            raise ApiError(
                503,
                "auth_unavailable",
                "Sign-in can't be checked right now",
                headers={"Retry-After": "10"},
            )
        raise InvalidTokenError

    async def _refresh(self) -> None:
        try:
            data = await self._fetch_keys()
            keys = {
                item["kid"]: jwt.PyJWK(item)
                for item in data["keys"]
                if item.get("kid") and item.get("alg") in ALGORITHMS
            }
        except (httpx.HTTPError, ValueError, KeyError, jwt.PyJWTError) as exc:
            # Known keys keep working through a short outage of the auth provider.
            logger.warning("signing keys not refreshed", extra={"error_type": type(exc).__name__})
            return
        self._keys = keys
        self._fetched_at = time.monotonic()
