import asyncio
from typing import Any

import httpx
import pytest
from knowledgeos_db import create_session_factory, tenant_session
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from support import Org, Person, unique_email

MISSING = "00000000-0000-4000-8000-000000000000"


def workspace_calls(user_id: str, invitation_id: str) -> list[tuple[str, str, Any]]:
    return [
        ("GET", "", None),
        ("PATCH", "", {"name": "Taken over"}),
        ("GET", "/members", None),
        ("PATCH", f"/members/{user_id}", {"role": "viewer"}),
        ("DELETE", f"/members/{user_id}", None),
        ("POST", "/ownership-transfer", {"user_id": user_id}),
        ("GET", "/invitations", None),
        ("POST", "/invitations", {"email": unique_email(), "role": "admin"}),
        ("DELETE", f"/invitations/{invitation_id}", None),
    ]


async def invite(org: Org, role: str = "member") -> dict[str, Any]:
    response = await org["owner"].call(
        "POST", f"{org.path}/invitations", json={"email": unique_email(), "role": role}, expect=201
    )
    body: dict[str, Any] = response.json()
    return body


async def test_outsiders_cannot_tell_the_workspace_exists(acme: Org, globex: Org) -> None:
    calls = workspace_calls(await acme["member"].id(), (await invite(acme))["id"])
    for method, path, body in calls:
        real = await globex["owner"].call(method, acme.path + path, json=body)
        fake = await globex["owner"].call(method, f"/orgs/no-such-org{path}", json=body)
        assert real.status_code == fake.status_code == 404, (method, path)
        assert real.json()["error"]["code"] == "workspace_not_found"
        assert real.json()["error"]["message"] == fake.json()["error"]["message"]
    assert len((await acme["owner"].call("GET", f"{acme.path}/members")).json()["items"]) == 4


async def test_ids_from_another_organization_are_404(acme: Org, globex: Org) -> None:
    """Globex's owner uses their own workspace, but Acme's IDs."""
    calls = workspace_calls(await acme["member"].id(), (await invite(acme))["id"])
    for method, path, body in calls:
        if any(part in path for part in ("/members/", "/invitations/", "transfer")):
            response = await globex["owner"].call(method, globex.path + path, json=body)
            assert response.status_code == 404, (method, path)


ALLOWED = {
    ("GET", ""): "viewer",
    ("GET", "/members"): "viewer",
    ("PATCH", ""): "admin",
    ("PATCH", "/members/"): "admin",
    ("DELETE", "/members/"): "admin",
    ("GET", "/invitations"): "admin",
    ("POST", "/invitations"): "admin",
    ("DELETE", "/invitations/"): "admin",
    ("POST", "/ownership-transfer"): "owner",
}


async def test_role_table(acme: Org) -> None:
    ranks = ["viewer", "member", "admin", "owner"]
    for role in ranks:
        for method, path, body in workspace_calls(MISSING, MISSING):
            minimum = ALLOWED[method, path.replace(MISSING, "")]
            response = await acme[role].call(method, acme.path + path, json=body)
            permitted = ranks.index(role) >= ranks.index(minimum)
            assert (response.status_code != 403) == permitted, (role, method, path)
            if not permitted:
                assert response.json()["error"]["code"] == "insufficient_role"


async def test_admin_has_no_power_over_the_owner(acme: Org) -> None:
    owner_id, admin_id = await acme["owner"].id(), await acme["admin"].id()
    member = f"{acme.path}/members"
    await acme["admin"].call("PATCH", f"{member}/{owner_id}", json={"role": "viewer"}, expect=403)
    await acme["admin"].call("DELETE", f"{member}/{owner_id}", expect=403)
    await acme["admin"].call("PATCH", f"{member}/{admin_id}", json={"role": "owner"}, expect=422)
    await acme["admin"].call(
        "POST", f"{acme.path}/invitations", json={"email": "x@x.test", "role": "owner"}, expect=422
    )


async def test_removal_and_demotion_apply_on_the_next_request(acme: Org) -> None:
    admin_id, member_id = await acme["admin"].id(), await acme["member"].id()
    owner, members = acme["owner"], f"{acme.path}/members"
    await acme["admin"].call("GET", f"{acme.path}/invitations", expect=200)
    await owner.call("PATCH", f"{members}/{admin_id}", json={"role": "member"}, expect=204)
    await acme["admin"].call("GET", f"{acme.path}/invitations", expect=403)
    await owner.call("DELETE", f"{members}/{member_id}", expect=204)
    await acme["member"].call("GET", acme.path, expect=404)
    assert (await acme["member"].call("GET", "/orgs")).json()["items"] == []
    assert (await acme["member"].call("GET", "/auth/me")).json()["memberships"] == []


async def test_the_last_owner_is_protected(acme: Org) -> None:
    owner_id = await acme["owner"].id()
    path = f"{acme.path}/members/{owner_id}"
    demoted = await acme["owner"].call("PATCH", path, json={"role": "admin"}, expect=409)
    removed = await acme["owner"].call("DELETE", path, expect=409)
    assert demoted.json()["error"]["code"] == removed.json()["error"]["code"] == "last_owner"


async def test_simultaneous_transfers_leave_exactly_one_owner(
    acme: Org, app_engine: AsyncEngine
) -> None:
    targets = [await acme[role].id() for role in ("admin", "member", "viewer")]
    factory = create_session_factory(app_engine)
    async with factory() as session, session.begin():
        await session.execute(text("SELECT set_config('app.slug_lookup', 'acme', true)"))
        tenant_id = await session.scalar(text("SELECT id FROM organizations"))
    # Hold the team lock so all three pass the first role check, then let them go together.
    async with tenant_session(factory, tenant_id=tenant_id) as session:
        await session.execute(text("SELECT id FROM organizations FOR NO KEY UPDATE"))
        requests = [
            asyncio.create_task(
                acme["owner"].call(
                    "POST", f"{acme.path}/ownership-transfer", json={"user_id": target}
                )
            )
            for target in targets
        ]
        done, _ = await asyncio.wait(requests, timeout=0.5)
        assert not done, "a team change went ahead without waiting for the lock"
    results = await asyncio.gather(*requests)
    assert sorted(r.status_code for r in results) == [204, 403, 403]
    items = (await acme["owner"].call("GET", f"{acme.path}/members")).json()["items"]
    roles = {item["user_id"]: item["role"] for item in items}
    assert list(roles.values()).count("owner") == 1
    assert roles[await acme["owner"].id()] == "admin"


@pytest.mark.parametrize("attempts", [4])
async def test_an_invitation_works_once(api: httpx.AsyncClient, acme: Org, attempts: int) -> None:
    person = Person(api, unique_email())
    invited = await acme["admin"].call(
        "POST", f"{acme.path}/invitations", json={"email": person.email, "role": "viewer"}
    )
    body = {"token": invited.json()["token"]}
    results = await asyncio.gather(
        *(person.call("POST", "/invitations/accept", json=body) for _ in range(attempts))
    )
    assert sorted(r.status_code for r in results) == [200] + [404] * (attempts - 1)
    assert (await person.call("GET", acme.path, expect=200)).json()["role"] == "viewer"


async def test_an_invitation_needs_the_invited_and_confirmed_email(
    api: httpx.AsyncClient, acme: Org, globex: Org
) -> None:
    person = Person(api, unique_email())
    invited = await acme["owner"].call(
        "POST", f"{acme.path}/invitations", json={"email": person.email, "role": "admin"}
    )
    body = {"token": invited.json()["token"]}
    thief = await globex["member"].call("POST", "/invitations/accept", json=body, expect=403)
    assert thief.json()["error"]["code"] == "invitation_email_mismatch"
    assert "acme" not in thief.text

    provider = api._transport.app.state.identity_provider  # type: ignore[attr-defined]
    provider.unconfirmed.add(person.email)
    unconfirmed = await person.call("POST", "/invitations/accept", json=body, expect=403)
    assert unconfirmed.json()["error"]["code"] == "email_not_verified"
    provider.unconfirmed.clear()
    await person.call("POST", "/invitations/accept", json=body, expect=200)
