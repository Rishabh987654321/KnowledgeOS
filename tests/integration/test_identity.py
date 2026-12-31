from datetime import UTC, datetime, timedelta

import httpx
import pytest
from knowledgeos_db import create_session_factory, tenant_session
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import Org, Person, subject, token, unique_email


async def test_create_and_list_organizations(api: httpx.AsyncClient) -> None:
    person = Person(api, unique_email())
    assert (await person.call("GET", "/auth/me", expect=200)).json()["memberships"] == []
    created = await person.call("POST", "/orgs", json={"name": "  Acme  ", "slug": "acme"})
    assert created.status_code == 201
    assert created.json() == {"name": "Acme", "slug": "acme", "role": "owner"}
    assert (await person.call("GET", "/orgs/acme")).json() == created.json()
    assert (await person.call("GET", "/auth/me")).json()["memberships"] == [created.json()]


async def test_slug_availability(api: httpx.AsyncClient, acme: Org) -> None:
    """The person asking is not in Acme, so this also proves the lookup sees past RLS."""
    person = Person(api, unique_email())
    for slug, status in (("acme", "taken"), ("admin", "reserved"), ("new-org", "free")):
        response = await person.call("GET", f"/slugs/{slug}/availability", expect=200)
        assert response.json() == {"slug": slug, "status": status}
    await person.call("GET", "/slugs/Not_Valid/availability", expect=422)


@pytest.mark.parametrize("slug", ["acme", "login"])
async def test_taken_and_reserved_slugs_are_refused(
    api: httpx.AsyncClient, acme: Org, slug: str
) -> None:
    person = Person(api, unique_email())
    response = await person.call("POST", "/orgs", json={"name": "X", "slug": slug}, expect=409)
    assert response.json()["error"]["code"] == "slug_taken"
    assert (await person.call("GET", "/orgs")).json()["items"] == []


async def test_changed_email_updates_the_same_user(api: httpx.AsyncClient) -> None:
    before = Person(api, "old@people.test")
    user_id = await before.id()
    renamed = token("new@people.test", sub=subject("old@people.test"))
    response = await api.get("/auth/me", headers={"Authorization": f"Bearer {renamed}"})
    assert response.json()["id"] == user_id
    assert response.json()["email"] == "new@people.test"


async def test_member_list_pages(acme: Org) -> None:
    seen: list[str] = []
    cursor = None
    for _ in range(4):
        params = {"limit": 1, **({"cursor": cursor} if cursor else {})}
        page = (await acme["viewer"].call("GET", f"{acme.path}/members", params=params)).json()
        seen += [item["email"] for item in page["items"]]
        cursor = page["next_cursor"]
    assert cursor is None
    assert seen == [f"{r}@acme.test" for r in ("owner", "admin", "member", "viewer")]
    for bad in ("nonsense", "bm8=", "MjAyNi0wMS0wMXx4"):
        await acme["viewer"].call("GET", f"{acme.path}/members", params={"cursor": bad}, expect=422)


async def test_inviting_again_replaces_the_link(api: httpx.AsyncClient, acme: Org) -> None:
    person = Person(api, unique_email())
    path = f"{acme.path}/invitations"
    first = await acme["owner"].call("POST", path, json={"email": person.email, "role": "admin"})
    second = await acme["owner"].call(
        "POST", path, json={"email": person.email.upper(), "role": "viewer"}, expect=201
    )
    listed = (await acme["owner"].call("GET", path)).json()["items"]
    assert [item["id"] for item in listed] == [second.json()["id"]]
    assert "token" not in listed[0]

    accept = "/invitations/accept"
    await person.call("POST", accept, json={"token": first.json()["token"]}, expect=404)
    joined = await person.call("POST", accept, json={"token": second.json()["token"]}, expect=200)
    assert joined.json() == {"name": "acme", "slug": "acme", "role": "viewer"}
    again = await acme["owner"].call("POST", path, json={"email": person.email, "role": "member"})
    assert again.json()["error"]["code"] == "already_member"


async def test_expired_and_revoked_invitations_fail(
    api: httpx.AsyncClient, acme: Org, app_engine: AsyncEngine
) -> None:
    person, path = Person(api, unique_email()), f"{acme.path}/invitations"
    body = {"email": person.email, "role": "member"}
    invited = (await acme["owner"].call("POST", path, json=body)).json()
    lifetime = datetime.fromisoformat(invited["expires_at"]) - datetime.now(UTC)
    assert timedelta(days=6, hours=23) < lifetime <= timedelta(days=7)

    factory = create_session_factory(app_engine)
    async with tenant_session(factory) as session:
        await session.execute(text("SELECT set_config('app.slug_lookup', 'acme', true)"))
        tenant_id = await session.scalar(text("SELECT id FROM organizations"))
    async with tenant_session(factory, tenant_id=tenant_id) as session:
        await session.execute(
            text("UPDATE invitations SET expires_at = now() WHERE accepted_at IS NULL")
        )
    accept = "/invitations/accept"
    await person.call("POST", accept, json={"token": invited["token"]}, expect=404)

    invited = (await acme["owner"].call("POST", path, json=body)).json()
    await acme["admin"].call("DELETE", f"{path}/{invited['id']}", expect=204)
    await person.call("POST", accept, json={"token": invited["token"]}, expect=404)
    await acme["admin"].call("DELETE", f"{path}/{invited['id']}", expect=404)


async def test_changes_are_audited(acme: Org, app_engine: AsyncEngine) -> None:
    member_id = await acme["member"].id()
    owner = acme["owner"]
    await owner.call("PATCH", acme.path, json={"name": "Acme Ltd"}, expect=200)
    path = f"{acme.path}/members/{member_id}"
    await owner.call("PATCH", path, json={"role": "viewer"}, expect=204)
    await owner.call("DELETE", path, expect=204)
    await owner.call(
        "POST",
        f"{acme.path}/ownership-transfer",
        json={"user_id": await acme["admin"].id()},
        expect=204,
    )
    factory = create_session_factory(app_engine)
    async with tenant_session(factory) as session:
        await session.execute(text("SELECT set_config('app.slug_lookup', 'acme', true)"))
        tenant_id = await session.scalar(text("SELECT id FROM organizations"))
    async with tenant_session(factory, tenant_id=tenant_id) as session:
        rows = (
            await session.execute(
                text("SELECT action, metadata FROM audit_logs ORDER BY created_at")
            )
        ).all()
    actions = [row.action for row in rows]
    assert actions[0] == "organization.created"
    assert actions.count("invitation.created") == actions.count("invitation.accepted") == 3
    assert actions[-4:] == [
        "organization.renamed",
        "member.role_changed",
        "member.removed",
        "ownership.transferred",
    ]
    assert rows[-3].metadata == {"from": "member", "to": "viewer"}
    assert "@" not in str(rows)
