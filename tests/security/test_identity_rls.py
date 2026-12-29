"""Phase 2 tables, straight through SQL as the runtime roles, with no help from the API."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import pytest
from knowledgeos_db import create_session_factory, tenant_session
from knowledgeos_db.models import Base
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

INSERTS = {
    "organization_members": "INSERT INTO organization_members (tenant_id, user_id, role)"
    " VALUES (:tenant, :user, 'member')",
    "invitations": "INSERT INTO invitations"
    " (tenant_id, email, role, token_hash, invited_by, expires_at)"
    " VALUES (:tenant, 'x@x.test', 'member', :unique, :user, now() + interval '1 day')",
    "tenant_domains": "INSERT INTO tenant_domains (hostname, tenant_id, type)"
    " VALUES (:unique, :tenant, 'platform')",
    "audit_logs": "INSERT INTO audit_logs (tenant_id, actor_id, action)"
    " VALUES (:tenant, :user, 'test')",
}
# Tables that hold no tenant data. Adding one here needs a reason in docs/Database.md.
NO_RLS = {"users", "alembic_version"}


@dataclass
class Seed:
    a: UUID
    b: UUID
    user_a: UUID
    user_b: UUID


@pytest.fixture
async def seed(app_engine: AsyncEngine, clean_database: None) -> Seed:
    seed = Seed(uuid4(), uuid4(), uuid4(), uuid4())
    factory = create_session_factory(app_engine)
    for tenant, user in ((seed.a, seed.user_a), (seed.b, seed.user_b)):
        async with tenant_session(factory, tenant_id=tenant) as session:
            await session.execute(
                text("INSERT INTO users (id, auth_subject, email) VALUES (:id, :s, :s)"),
                {"id": user, "s": str(user)},
            )
            await session.execute(
                text("INSERT INTO organizations (id, name, slug) VALUES (:id, 'n', :slug)"),
                {"id": tenant, "slug": f"org-{tenant.hex[:12]}"},
            )
            for statement in INSERTS.values():
                await session.execute(text(statement), values(statement, tenant, user))
    return seed


def values(statement: str, tenant: UUID, user: UUID) -> dict[str, Any]:
    options = {"tenant": tenant, "user": user, "unique": uuid4().hex}
    return {name: value for name, value in options.items() if f":{name}" in statement}


async def test_only_listed_tables_lack_rls(owner_engine: AsyncEngine) -> None:
    async with owner_engine.connect() as connection:
        unprotected = await connection.scalars(
            text(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')"
                " AND NOT (c.relrowsecurity AND c.relforcerowsecurity)"
            )
        )
        assert set(unprotected) == NO_RLS


def test_every_tenant_model_is_covered_here() -> None:
    tenant_tables = {t.name for t in Base.metadata.tables.values() if "tenant_id" in t.columns}
    assert tenant_tables == set(INSERTS)


@pytest.mark.parametrize("role_engine", ["app_engine", "worker_engine"], indirect=True)
@pytest.mark.parametrize("table", [*INSERTS, "organizations"])
async def test_rows_stay_in_their_tenant(role_engine: AsyncEngine, seed: Seed, table: str) -> None:
    factory = create_session_factory(role_engine)
    column = "id" if table == "organizations" else "tenant_id"
    query = text(f"SELECT {column} FROM {table}")  # noqa: S608
    async with factory() as session:
        assert list(await session.scalars(query)) == []
    async with tenant_session(factory, tenant_id=seed.a) as session:
        assert set(await session.scalars(query)) == {seed.a}
    async with tenant_session(factory, tenant_id=uuid4(), user_id=uuid4()) as session:
        assert list(await session.scalars(query)) == []


@pytest.mark.parametrize("table", INSERTS)
async def test_cannot_insert_for_another_tenant(
    app_engine: AsyncEngine, seed: Seed, table: str
) -> None:
    factory = create_session_factory(app_engine)
    with pytest.raises(ProgrammingError, match="row-level security"):
        async with tenant_session(factory, tenant_id=seed.a, user_id=seed.user_a) as session:
            await session.execute(text(INSERTS[table]), values(INSERTS[table], seed.b, seed.user_a))


async def test_cannot_change_or_delete_another_tenants_rows(
    app_engine: AsyncEngine, seed: Seed
) -> None:
    factory = create_session_factory(app_engine)
    async with tenant_session(factory, tenant_id=seed.a, user_id=seed.user_b) as session:
        # user_b can *see* their own membership of B here, but must not be able to change it.
        for statement in (
            "UPDATE organization_members SET role = 'owner' WHERE tenant_id = :b",
            "DELETE FROM organization_members WHERE tenant_id = :b",
            "UPDATE organizations SET name = 'taken over' WHERE id = :b",
            "DELETE FROM organizations WHERE id = :b",
            "DELETE FROM invitations WHERE tenant_id = :b",
        ):
            result: Any = await session.execute(text(statement), {"b": seed.b})
            assert result.rowcount == 0, statement
    with pytest.raises(ProgrammingError, match="row-level security"):
        async with tenant_session(factory, tenant_id=seed.a) as session:
            await session.execute(
                text("UPDATE invitations SET tenant_id = :b WHERE tenant_id = :a"),
                {"a": seed.a, "b": seed.b},
            )


async def test_before_a_tenant_is_chosen_only_active_memberships_show(
    app_engine: AsyncEngine, seed: Seed
) -> None:
    factory = create_session_factory(app_engine)
    orgs = text("SELECT id FROM organizations")
    async with tenant_session(factory, user_id=seed.user_a) as session:
        assert list(await session.scalars(orgs)) == [seed.a]
        assert list(await session.scalars(text("SELECT tenant_id FROM invitations"))) == []
    async with tenant_session(factory, tenant_id=seed.a) as session:
        await session.execute(text("UPDATE organization_members SET status = 'suspended'"))
    async with tenant_session(factory, user_id=seed.user_a) as session:
        assert list(await session.scalars(orgs)) == []


async def test_lookups_show_exactly_one_row(app_engine: AsyncEngine, seed: Seed) -> None:
    factory = create_session_factory(app_engine)
    async with tenant_session(factory, tenant_id=seed.b) as session:
        slug = await session.scalar(text("SELECT slug FROM organizations"))
        token_hash = await session.scalar(text("SELECT token_hash FROM invitations"))
    async with tenant_session(factory, user_id=seed.user_a) as session:
        await session.execute(
            text(
                "SELECT set_config('app.slug_lookup', :slug, true),"
                " set_config('app.invite_token_hash', :hash, true)"
            ),
            {"slug": slug, "hash": token_hash},
        )
        assert set(await session.scalars(text("SELECT id FROM organizations"))) == {seed.a, seed.b}
        assert list(await session.scalars(text("SELECT tenant_id FROM invitations"))) == [seed.b]
        # Being able to find a row gives no right to change it.
        renamed: Any = await session.execute(text("UPDATE organizations SET name = 'x'"))
        assert renamed.rowcount == 0
        deleted: Any = await session.execute(text("DELETE FROM invitations"))
        assert deleted.rowcount == 0
    async with factory() as session:  # neither lookup outlives its transaction
        assert list(await session.scalars(text("SELECT id FROM organizations"))) == []
        assert list(await session.scalars(text("SELECT id FROM invitations"))) == []


@pytest.mark.parametrize("role_engine", ["app_engine", "worker_engine"], indirect=True)
@pytest.mark.parametrize(
    "statement", ["UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs"]
)
async def test_audit_log_is_append_only(
    role_engine: AsyncEngine, seed: Seed, statement: str
) -> None:
    factory = create_session_factory(role_engine)
    with pytest.raises(ProgrammingError, match="permission denied"):
        async with tenant_session(factory, tenant_id=seed.a) as session:
            await session.execute(text(statement))


@pytest.mark.parametrize("slug", ["ab", "-abc", "abc-", "Abc", "a b", "a" * 41, "a_b", ""])
async def test_database_rejects_bad_slugs(
    app_engine: AsyncEngine, clean_database: None, slug: str
) -> None:
    factory, tenant = create_session_factory(app_engine), uuid4()
    with pytest.raises(IntegrityError):
        async with tenant_session(factory, tenant_id=tenant) as session:
            await session.execute(
                text("INSERT INTO organizations (id, name, slug) VALUES (:id, 'n', :slug)"),
                {"id": tenant, "slug": slug},
            )
