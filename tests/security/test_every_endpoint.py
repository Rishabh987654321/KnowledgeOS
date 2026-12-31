"""Every endpoint, tried by everyone who must not get through.

The list of endpoints comes from the running API. A new one fails here until someone has decided
who may use it and added it to RULES.
"""

import asyncio
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import Org, Person, create_collection, unique_email

ORG = "/orgs/{slug}"
ROLES = ["viewer", "member", "admin", "owner"]


@dataclass(frozen=True)
class Rule:
    """`private` means a colleague without access to the item gets a 404, whatever their role."""

    role: str = "viewer"
    private: bool = False
    body: dict[str, Any] | None = None


# {braces} in a body are filled in with Acme's real IDs, like those in the path.
RULES = {
    ("GET", ""): Rule(),
    ("PATCH", ""): Rule("admin", body={"name": "Taken over"}),
    ("GET", "/members"): Rule(),
    ("PATCH", "/members/{user_id}"): Rule("admin", body={"role": "viewer"}),
    ("DELETE", "/members/{user_id}"): Rule("admin"),
    ("POST", "/ownership-transfer"): Rule("owner", body={"user_id": "{user_id}"}),
    ("GET", "/invitations"): Rule("admin"),
    ("POST", "/invitations"): Rule("admin", body={"email": unique_email(), "role": "admin"}),
    ("DELETE", "/invitations/{invitation_id}"): Rule("admin"),
    ("GET", "/collections"): Rule(),
    ("POST", "/collections"): Rule("member", body={"name": "New"}),
    ("GET", "/collections/private"): Rule("admin"),
    ("GET", "/collections/{collection_id}"): Rule(private=True),
    ("PATCH", "/collections/{collection_id}"): Rule(private=True, body={"name": "Taken over"}),
    ("DELETE", "/collections/{collection_id}"): Rule(private=True),
    ("GET", "/collections/{collection_id}/members"): Rule(private=True),
    ("PUT", "/collections/{collection_id}/members/{user_id}"): Rule(
        private=True, body={"access_level": "manage"}
    ),
    ("DELETE", "/collections/{collection_id}/members/{user_id}"): Rule(private=True),
    ("GET", "/documents"): Rule(),
    ("POST", "/documents/uploads"): Rule(
        private=True,
        body={"collection_id": "{collection_id}", "filename": "a.pdf", "size_bytes": 5},
    ),
    ("POST", "/documents/uploads/{version_id}/complete"): Rule(private=True),
    ("GET", "/documents/{document_id}"): Rule(private=True),
    ("GET", "/documents/{document_id}/versions"): Rule(private=True),
    ("GET", "/documents/{document_id}/download-url"): Rule(private=True),
    ("POST", "/documents/{document_id}/uploads"): Rule(
        private=True, body={"filename": "a.pdf", "size_bytes": 5}
    ),
    ("PUT", "/documents/{document_id}/active-version"): Rule(
        private=True, body={"version_id": "{version_id}"}
    ),
    ("POST", "/documents/{document_id}/reindex"): Rule(private=True),
    ("DELETE", "/documents/{document_id}"): Rule(private=True),
    ("GET", "/dashboard"): Rule(),
    ("GET", "/usage"): Rule("admin"),
    ("GET", "/audit-logs"): Rule("admin"),
    ("GET", "/jobs/{job_id}"): Rule(private=True),
    ("POST", "/jobs/{job_id}/retry"): Rule(private=True),
    ("GET", "/questions-left"): Rule(),
    ("GET", "/suggested-questions"): Rule(),
    ("GET", "/conversations"): Rule(),
    ("POST", "/conversations"): Rule(),
    ("GET", "/conversations/{conversation_id}"): Rule(private=True),
    ("PATCH", "/conversations/{conversation_id}"): Rule(private=True, body={"title": "Mine"}),
    ("DELETE", "/conversations/{conversation_id}"): Rule(private=True),
    ("GET", "/conversations/{conversation_id}/messages"): Rule(private=True),
    ("GET", "/conversations/{conversation_id}/messages/{message_id}/sources/{source_id}"): Rule(
        private=True
    ),
    ("PUT", "/conversations/{conversation_id}/messages/{message_id}/feedback"): Rule(
        private=True, body={"value": "helpful"}
    ),
    ("POST", "/conversations/{conversation_id}/messages/stream"): Rule(
        private=True, body={"client_message_id": str(uuid4()), "message": "What is secret?"}
    ),
}
# Not inside an organization: they only ever act for the person whose token it is.
PERSONAL = {
    ("GET", "/auth/me"),
    ("DELETE", "/auth/me"),
    ("GET", "/auth/me/deletion"),
    ("GET", "/orgs"),
    ("POST", "/orgs"),
    ("GET", "/slugs/{slug}/availability"),
    ("POST", "/invitations/accept"),
}
PUBLIC = {("GET", "/health/live"), ("GET", "/health/ready"), ("POST", "/contact")}
# Admins manage who may open a private collection, without opening it themselves (docs/Api.md).
ADMIN_LETS_IN = "/collections/{collection_id}/members"


@dataclass
class Target:
    """Acme's private things, all belonging to its member."""

    ids: dict[str, str]
    secrets: list[str]

    def fill(self, value: str) -> str:
        return re.sub(r"\{(\w+)\}", lambda m: self.ids[m[1]], value)

    async def attack(
        self, person: Person, base: str, method: str, path: str, rule: Rule
    ) -> httpx.Response:
        body = rule.body and {
            k: self.fill(v) if isinstance(v, str) else v for k, v in rule.body.items()
        }
        return await person.call(method, base + self.fill(path), json=body)

    async def picture(self, acme: Org) -> list[Any]:
        """Everything the attacks try to change, to compare before and after."""
        looks = [
            ("member", "/members"),
            ("owner", "/invitations"),
            ("owner", "/collections/private"),
            ("member", "/collections/{collection_id}"),
            ("member", "/collections/{collection_id}/members"),
            ("member", "/documents"),
            ("member", "/jobs/{job_id}"),
            ("member", "/conversations/{conversation_id}"),
            ("member", "/conversations/{conversation_id}/messages"),
        ]
        return [
            (await acme[role].call("GET", acme.path + self.fill(path), expect=200)).json()
            for role, path in looks
        ]


@pytest.fixture
async def target(acme: Org, handbook: str) -> Target:
    member = acme["member"]
    document = (await member.call("GET", f"{acme.path}/documents")).json()["items"][0]
    chat = (await member.call("POST", f"{acme.path}/conversations", expect=201)).json()["id"]
    question = "How many working days of annual leave do employees receive?"
    await member.call(
        "POST",
        f"{acme.path}/conversations/{chat}/messages/stream",
        json={"client_message_id": str(uuid4()), "message": question},
        expect=200,
    )
    messages = (await member.call("GET", f"{acme.path}/conversations/{chat}/messages")).json()
    assert messages["items"][0]["citations"][0]["source_id"] == "S1"
    invited = await acme["owner"].call(
        "POST", f"{acme.path}/invitations", json={"email": unique_email(), "role": "viewer"}
    )
    ids = {
        "slug": acme.slug,
        "user_id": await member.id(),
        "invitation_id": invited.json()["id"],
        "collection_id": handbook,
        "document_id": document["id"],
        "version_id": document["latest_version"]["id"],
        "job_id": document["latest_version"]["job_id"],
        "conversation_id": chat,
        "message_id": messages["items"][0]["id"],
        "source_id": "S1",
    }
    private = ("collection_id", "document_id", "version_id", "job_id", "conversation_id")
    return Target(ids, [*(ids[name] for name in private), question, "twenty", "handbook"])


async def test_every_endpoint_has_a_rule(api: httpx.AsyncClient) -> None:
    schema = (await api.get("http://test/api/v1/openapi.json")).json()
    found = {
        (method.upper(), path.removeprefix("/api/v1"))
        for path, methods in schema["paths"].items()
        for method in methods
    }
    assert found == {(method, ORG + path) for method, path in RULES} | PERSONAL | PUBLIC


async def test_outsiders_find_nothing(acme: Org, globex: Org, target: Target) -> None:
    """The owner of another organization, who somehow knows every one of Acme's real IDs."""
    before, outsider = await target.picture(acme), globex["owner"]
    for (method, path), rule in RULES.items():
        response = await target.attack(outsider, acme.path, method, path, rule)
        assert response.status_code == 404, (method, path)
        assert response.json()["error"]["code"] == "workspace_not_found", (method, path)
    assert await target.picture(acme) == before


@pytest.fixture(params=["with rls", "without rls"])
async def safety_net(
    request: pytest.FixtureRequest, owner_engine: AsyncEngine, target: Target
) -> AsyncIterator[None]:
    """Without the net, the API's own checks have to hold by themselves."""
    if request.param == "with rls":
        yield
        return
    async with owner_engine.connect() as connection:
        tables = list(
            await connection.scalars(
                text(
                    "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                    " AND relkind = 'r' AND relrowsecurity"
                )
            )
        )

    async def switch(state: str) -> None:
        async with owner_engine.begin() as connection:
            for table in tables:
                await connection.execute(text(f"ALTER TABLE {table} {state} ROW LEVEL SECURITY"))

    await switch("DISABLE")
    try:
        yield
    finally:
        await switch("ENABLE")


@pytest.mark.usefixtures("safety_net")
async def test_real_ids_do_not_work_in_another_organization(
    acme: Org, globex: Org, target: Target
) -> None:
    before, outsider = await target.picture(acme), globex["owner"]
    for (method, path), rule in RULES.items():
        response = await target.attack(outsider, globex.path, method, path, rule)
        if re.search(r"\{\w+\}", f"{path} {rule.body}"):
            assert response.status_code == 404, (method, path, response.text)
        for secret in target.secrets:
            assert secret not in response.text, (method, path)
    assert await target.picture(acme) == before


async def test_colleagues_without_access_find_nothing(acme: Org, target: Target) -> None:
    before = await target.picture(acme)
    for role in ("viewer", "admin", "owner"):
        for (method, path), rule in RULES.items():
            if not rule.private or (path.startswith(ADMIN_LETS_IN) and role != "viewer"):
                continue
            response = await target.attack(acme[role], acme.path, method, path, rule)
            assert response.status_code == 404, (role, method, path, response.text)
    for role in ("viewer", "owner"):
        for path in ("/collections", "/documents", "/conversations"):
            listed = await acme[role].call("GET", acme.path + path, expect=200)
            assert not [s for s in target.secrets if s in listed.text], (role, path)
    assert await target.picture(acme) == before


async def test_roles_that_are_too_low_are_refused(acme: Org, target: Target) -> None:
    before = await target.picture(acme)
    for (method, path), rule in RULES.items():
        for role in ROLES[: ROLES.index(rule.role)]:
            response = await target.attack(acme[role], acme.path, method, path, rule)
            assert response.status_code == 403, (role, method, path)
            assert response.json()["error"]["code"] == "insufficient_role"
    assert await target.picture(acme) == before


async def test_someone_who_was_removed_loses_everything_at_once(acme: Org, target: Target) -> None:
    member = acme["member"]
    await acme["owner"].call("DELETE", f"{acme.path}/members/{await member.id()}", expect=204)
    for (method, path), rule in RULES.items():
        response = await target.attack(member, acme.path, method, path, rule)
        assert response.status_code == 404, (method, path)


async def test_two_organizations_at_the_same_moment(acme: Org, globex: Org) -> None:
    """Many requests share a few database connections. None may see the other's rows."""
    mine = {
        org.slug: await create_collection(org, name=f"{org.slug} plans") for org in (acme, globex)
    }

    async def look(org: Org, role: str, path: str) -> None:
        response = await org[role].call("GET", f"{org.path}{path}", expect=200)
        other = "globex" if org.slug == "acme" else "acme"
        assert org.slug in response.text
        assert other not in response.text
        if path == "/collections":
            assert [item["id"] for item in response.json()["items"]] == [mine[org.slug]]

    await asyncio.gather(
        *(
            look(org, role, path)
            for _ in range(10)
            for role in ROLES
            for path in ("", "/members", "/collections")
            for org in (acme, globex)
        )
    )
