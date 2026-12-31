import logging
from typing import Protocol

import httpx

from app.core.errors import ApiError

logger = logging.getLogger("app.auth")


class IdentityProvider(Protocol):
    async def confirmed_email(self, access_token: str) -> str | None:
        """The user's email if the provider has confirmed it, in lower case."""
        ...

    async def delete_login(self, access_token: str) -> bool:
        """False when the login could not be deleted and still works."""
        ...


class SupabaseIdentityProvider:
    """Asks the auth server, because profile data inside a token can be edited by its user."""

    def __init__(self, client: httpx.AsyncClient, *, issuer: str, publishable_key: str) -> None:
        self._client = client
        self._url = f"{issuer.rstrip('/')}/user"
        # A small database function (scripts/supabase_delete_account.sql) that deletes only the
        # person who calls it. The alternative is a secret key that can do anything to anyone.
        project = issuer.rstrip("/").removesuffix("/auth/v1")
        self._delete_url = f"{project}/rest/v1/rpc/delete_my_account"
        self._key = publishable_key

    async def confirmed_email(self, access_token: str) -> str | None:
        try:
            response = await self._client.get(
                self._url,
                headers={"apikey": self._key, "Authorization": f"Bearer {access_token}"},
            )
            if response.status_code in (401, 403):
                raise ApiError(401, "unauthenticated", "Sign in again to continue")
            response.raise_for_status()
            user = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ApiError(
                503,
                "auth_unavailable",
                "Your email can't be checked right now",
                headers={"Retry-After": "10"},
            ) from exc
        email = user.get("email")
        return email.strip().lower() if email and user.get("email_confirmed_at") else None

    async def delete_login(self, access_token: str) -> bool:
        try:
            response = await self._client.post(
                self._delete_url,
                headers={"apikey": self._key, "Authorization": f"Bearer {access_token}"},
                json={},
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            logger.error(
                "login not deleted", extra={"error_type": type(exc).__name__, "status": status}
            )
            return False
        return True
