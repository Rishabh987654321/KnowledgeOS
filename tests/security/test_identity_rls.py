"""Every tenant table, straight through SQL as the runtime roles, with no help from the API."""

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
    # In the order they depend on each other. Each tenant's IDs are derived from its own ID.
    "collections": "INSERT INTO collections (id, tenant_id, name, created_by)"
    " VALUES (:tenant, :tenant, :unique, :user)",
    "collection_members": "INSERT INTO collection_members"
    " (tenant_id, collection_id, user_id, access_level)"
    " VALUES (:tenant, :tenant, :user, 'read')",
    "documents": "INSERT INTO documents (id, tenant_id, collection_id, title, uploaded_by)"
    " VALUES (:tenant, :tenant, :tenant, 't', :user)",
    "document_versions": "INSERT INTO document_versions (id, tenant_id, document_id,"
    " version_number, original_filename, mime_type, size_bytes, storage_key, status, uploaded_by)"
    " VALUES (:tenant, :tenant, :tenant, 1, 'f', 'text/plain', 1, :unique, 'ready', :user)",
    "ingestion_jobs": "INSERT INTO ingestion_jobs (tenant_id, document_id, version_id, kind)"
    " VALUES (:tenant, :tenant, :tenant, 'ingest')",
    "parent_sections": "INSERT INTO parent_sections"
    " (id, tenant_id, version_id, section_index, content, token_count)"
    " VALUES (:tenant, :tenant, :tenant, 0, 'c', 1)",
    "chunks": "INSERT INTO chunks (tenant_id, version_id, parent_section_id, chunk_index, content,"
    " token_count, embedding, embedding_model)"
    " VALUES (:tenant, :tenant, :tenant, 0, 'c', 1, array_fill(0.1, ARRAY[1024])::vector, 'm')",
    "usage_events": "INSERT INTO usage_events (tenant_id, user_id, kind, provider, model)"
    " VALUES (:tenant, :user, 'chat', 'p', 'm')",
    "conversations": "INSERT INTO conversations (id, tenant_id, user_id)"
    " VALUES (:tenant, :tenant, :user)",
    "messages": "INSERT INTO messages (id, tenant_id, conversation_id, role, status)"
    " VALUES (:tenant, :tenant, :tenant, 'user', 'complete')",
    "message_citations": "INSERT INTO message_citations (tenant_id, message_id, source_label,"
    " document_id, version_id, chunk_id, document_title)"
    " VALUES (:tenant, :tenant, 'S1', :tenant, :tenant, :tenant, 't')",
    "answer_feedback": "INSERT INTO answer_feedback (tenant_id, message_id, user_id, value)"
    " VALUES (:tenant, :tenant, :user, 'helpful')",
}
# Private to their author, so being in the right tenant isn't enough to see them.
PRIVATE_TO_AUTHOR = ("conversations", "messages", "message_citations")
# Refused twice over: by RLS, and because this role has no such right at all.
REFUSED = "row-level security|permission denied"
# What each role may do. A new table starts with nothing, so it has to be added here on purpose.
S, SI, SU, SIU, SID, SUD, ALL = (
    {"SELECT"},
    {"SELECT", "INSERT"},
    {"SELECT", "UPDATE"},
    {"SELECT", "INSERT", "UPDATE"},
    {"SELECT", "INSERT", "DELETE"},
    {"SELECT", "UPDATE", "DELETE"},
    {"SELECT", "INSERT", "UPDATE", "DELETE"},
)
RIGHTS: dict[str, dict[str, set[str]]] = {
    "knowledgeos_app": {
        "users": SIU,
        "organizations": SIU,
        "organization_members": ALL,
        "invitations": ALL,
        "tenant_domains": S,
        "audit_logs": SI,
        "collections": ALL,
        "collection_members": ALL,
        "documents": ALL,
        "document_versions": ALL,
        "ingestion_jobs": SI,
        "parent_sections": S,
        "chunks": S,
        "usage_events": ALL,
        "provider_daily_usage": SIU,
        "rate_limits": SIU,
        "conversations": ALL,
        "messages": ALL,
        "message_citations": ALL,
        "answer_feedback": ALL,
    },
    "knowledgeos_worker": {
        "ingestion_jobs": SU,
        "documents": SUD,
        "document_versions": SUD,
        "parent_sections": SID,
        "chunks": SID,
        "message_citations": SU,
        "usage_events": {"INSERT"},
        "provider_daily_usage": SIU,
    },
}
# The worker claims jobs from every tenant, so it sees them all. Tested on its own below.
WORKER_SEES_ALL = {"ingestion_jobs"}
# Tables that hold no tenant data. Adding one here needs a reason in docs/Database.md.
NO_RLS = {"users", "alembic_version", "provider_daily_usage"}


@dataclass
class Seed:
    a: UUID
    b: UUID
    user_a: UUID
    user_b: UUID


@pytest.fixture
async def seed(owner_engine: AsyncEngine, clean_database: None) -> Seed:
    """As the owner, who is bound by RLS too: no runtime role may write to every table."""
    seed = Seed(uuid4(), uuid4(), uuid4(), uuid4())
    factory = create_session_factory(owner_engine)
    for tenant, user in ((seed.a, seed.user_a), (seed.b, seed.user_b)):
        async with tenant_session(factory, tenant_id=tenant, user_id=user) as session:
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


async def test_each_role_has_only_the_rights_it_needs(owner_engine: AsyncEngine) -> None:
    async with owner_engine.connect() as connection:
        rows = await connection.execute(
            text(
                "SELECT grantee, table_name, privilege_type"
                " FROM information_schema.role_table_grants WHERE table_schema = 'public'"
                " AND grantee <> 'knowledgeos_owner'"
            )
        )
        found: dict[str, dict[str, set[str]]] = {}
        for role, table, right in rows:
            found.setdefault(role, {}).setdefault(table, set()).add(right)
    assert found == RIGHTS


async def test_people_see_and_change_only_their_own_limits(
    app_engine: AsyncEngine, seed: Seed
) -> None:
    factory = create_session_factory(app_engine)
    add = text("INSERT INTO rate_limits (user_id, action) VALUES (:user, 'upload')")
    async with tenant_session(factory, user_id=seed.user_a) as session:
        await session.execute(add, {"user": seed.user_a})
    for other in (seed.user_b, None):
        async with tenant_session(factory, tenant_id=seed.a, user_id=other) as session:
            assert list(await session.scalars(text("SELECT user_id FROM rate_limits"))) == []
            changed: Any = await session.execute(text("UPDATE rate_limits SET count = 0"))
            assert changed.rowcount == 0
    with pytest.raises(ProgrammingError, match="row-level security"):
        async with tenant_session(factory, user_id=seed.user_b) as session:
            await session.execute(add, {"user": seed.user_a})


async def test_a_colleague_counts_ratings_but_cannot_change_or_add_them(
    app_engine: AsyncEngine, seed: Seed
) -> None:
    factory = create_session_factory(app_engine)
    async with tenant_session(factory, tenant_id=seed.a, user_id=seed.user_b) as session:
        assert len((await session.execute(text("SELECT * FROM answer_feedback"))).all()) == 1
        for change in (
            "UPDATE answer_feedback SET value = 'not_helpful'",
            "DELETE FROM answer_feedback",
        ):
            changed: Any = await session.execute(text(change))
            assert changed.rowcount == 0
        await session.execute(text("SAVEPOINT before"))
        with pytest.raises(ProgrammingError, match="row-level security"):
            await session.execute(
                text(INSERTS["answer_feedback"]), {"tenant": seed.a, "user": seed.user_b}
            )
        await session.execute(text("ROLLBACK TO before"))


async def test_deleting_an_account_reaches_only_that_persons_rows(
    app_engine: AsyncEngine, owner_engine: AsyncEngine, seed: Seed
) -> None:
    """Without a tenant, which is the only time these policies apply."""
    async with tenant_session(create_session_factory(owner_engine), tenant_id=seed.b) as session:
        await session.execute(
            text("UPDATE invitations SET email = :email"), {"email": str(seed.user_a)}
        )
    factory = create_session_factory(app_engine)
    counts = {}
    for user in (seed.user_a, seed.user_b, None):
        async with tenant_session(factory, user_id=user) as session:
            for table in ("conversations", "invitations"):
                rows = list(await session.scalars(text(f"SELECT tenant_id FROM {table}")))  # noqa: S608
                counts[user, table] = rows
    assert counts == {
        (seed.user_a, "conversations"): [seed.a],
        (seed.user_a, "invitations"): [seed.b],
        (seed.user_b, "conversations"): [seed.b],
        (seed.user_b, "invitations"): [],
        (None, "conversations"): [],
        (None, "invitations"): [],
    }
    # Inside another tenant, a person's own rows elsewhere stay out of reach.
    async with tenant_session(factory, tenant_id=seed.b, user_id=seed.user_a) as session:
        assert list(await session.scalars(text("SELECT id FROM conversations"))) == []
        deleted: Any = await session.execute(text("DELETE FROM conversations"))
        assert deleted.rowcount == 0


def test_every_tenant_model_is_covered_here() -> None:
    tenant_tables = {t.name for t in Base.metadata.tables.values() if "tenant_id" in t.columns}
    assert tenant_tables == set(INSERTS)


@pytest.mark.parametrize("role_engine", ["app_engine", "worker_engine"], indirect=True)
@pytest.mark.parametrize("table", [*INSERTS, "organizations"])
async def test_rows_stay_in_their_tenant(
    role_engine: AsyncEngine, seed: Seed, table: str, request: pytest.FixtureRequest
) -> None:
    if table in WORKER_SEES_ALL and "worker_engine" in request.node.name:
        async with role_engine.connect() as connection:
            tenants = await connection.scalars(text(f"SELECT tenant_id FROM {table}"))  # noqa: S608
            assert set(tenants) == {seed.a, seed.b}
        return
    factory = create_session_factory(role_engine)
    role = "knowledgeos_worker" if "worker_engine" in request.node.name else "knowledgeos_app"
    if "SELECT" not in RIGHTS[role].get(table, set()):
        with pytest.raises(ProgrammingError, match="permission denied"):
            async with tenant_session(factory, tenant_id=seed.a, user_id=seed.user_a) as session:
                await session.execute(text(f"SELECT 1 FROM {table}"))  # noqa: S608
        return
    column = "id" if table == "organizations" else "tenant_id"
    query = text(f"SELECT {column} FROM {table}")  # noqa: S608
    async with factory() as session:
        assert list(await session.scalars(query)) == []
    async with tenant_session(factory, tenant_id=seed.a, user_id=seed.user_a) as session:
        assert set(await session.scalars(query)) == {seed.a}
    async with tenant_session(factory, tenant_id=uuid4(), user_id=uuid4()) as session:
        assert list(await session.scalars(query)) == []


@pytest.mark.parametrize("table", INSERTS)
async def test_cannot_insert_for_another_tenant(
    app_engine: AsyncEngine, seed: Seed, table: str
) -> None:
    factory = create_session_factory(app_engine)
    with pytest.raises(ProgrammingError, match=REFUSED):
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
            "DELETE FROM invitations WHERE tenant_id = :b",
            "UPDATE collections SET visibility = 'org' WHERE tenant_id = :b",
            "DELETE FROM collection_members WHERE tenant_id = :b",
            "UPDATE documents SET title = 'x' WHERE tenant_id = :b",
            "UPDATE document_versions SET status = 'failed' WHERE tenant_id = :b",
            "DELETE FROM usage_events WHERE tenant_id = :b",
            "UPDATE conversations SET title = 'x' WHERE tenant_id = :b",
            "UPDATE messages SET content = 'x' WHERE tenant_id = :b",
            "UPDATE message_citations SET snippet = 'x' WHERE tenant_id = :b",
        ):
            result: Any = await session.execute(text(statement), {"b": seed.b})
            assert result.rowcount == 0, statement
    # Nobody may do these through the app, not even in their own organization.
    for forbidden in (
        "DELETE FROM organizations WHERE id = :b",
        "DELETE FROM ingestion_jobs WHERE tenant_id = :b",
        "UPDATE parent_sections SET content = 'x' WHERE tenant_id = :b",
        "UPDATE chunks SET content = 'x' WHERE tenant_id = :b",
    ):
        with pytest.raises(ProgrammingError, match="permission denied"):
            async with tenant_session(factory, tenant_id=seed.a) as session:
                await session.execute(text(forbidden), {"b": seed.b})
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


async def test_worker_finds_unfinished_uploads_but_no_other_versions(
    worker_engine: AsyncEngine, seed: Seed
) -> None:
    factory = create_session_factory(worker_engine)
    versions = text("SELECT tenant_id FROM document_versions")
    async with tenant_session(factory, tenant_id=seed.b) as session:
        await session.execute(text("UPDATE document_versions SET status = 'pending_upload'"))
    async with factory() as session:
        assert list(await session.scalars(versions)) == [seed.b]  # not the finished one of A
        # Finding it gives no right to change or delete it without choosing the tenant.
        deleted: Any = await session.execute(text("DELETE FROM document_versions"))
        assert deleted.rowcount == 0


async def test_a_document_cannot_point_at_another_documents_version(
    app_engine: AsyncEngine, seed: Seed
) -> None:
    factory = create_session_factory(app_engine)
    other = uuid4()
    async with tenant_session(factory, tenant_id=seed.a) as session:
        await session.execute(
            text(
                "INSERT INTO documents (id, tenant_id, collection_id, title, uploaded_by)"
                " VALUES (:id, :tenant, :tenant, 't', :user)"
            ),
            {"id": other, "tenant": seed.a, "user": seed.user_a},
        )
    for version in (seed.a, seed.b):  # another document's, then another tenant's
        with pytest.raises(IntegrityError, match="documents_current_version_fk"):
            async with tenant_session(factory, tenant_id=seed.a) as session:
                await session.execute(
                    text("UPDATE documents SET current_version_id = :v WHERE id = :id"),
                    {"v": version, "id": other},
                )


@pytest.mark.parametrize("table", PRIVATE_TO_AUTHOR)
async def test_conversations_are_private_to_their_author(
    app_engine: AsyncEngine, seed: Seed, table: str
) -> None:
    factory = create_session_factory(app_engine)
    # A colleague, or nobody in particular, in the very same organization.
    for colleague in (seed.user_b, None):
        async with tenant_session(factory, tenant_id=seed.a, user_id=colleague) as session:
            assert list(await session.scalars(text(f"SELECT id FROM {table}"))) == []  # noqa: S608
            changed: Any = await session.execute(text(f"DELETE FROM {table}"))  # noqa: S608
            assert changed.rowcount == 0
        with pytest.raises(ProgrammingError, match="row-level security"):
            async with tenant_session(factory, tenant_id=seed.a, user_id=colleague) as session:
                await session.execute(
                    text(INSERTS[table]), values(INSERTS[table], seed.a, seed.user_a)
                )


async def test_the_worker_can_clear_citations_but_not_read_messages(
    worker_engine: AsyncEngine, seed: Seed
) -> None:
    factory = create_session_factory(worker_engine)
    async with tenant_session(factory, tenant_id=seed.a) as session:
        cleared: Any = await session.execute(text("UPDATE message_citations SET snippet = NULL"))
        assert cleared.rowcount == 1  # not the other tenant's
    with pytest.raises(ProgrammingError, match="permission denied"):
        async with tenant_session(factory, tenant_id=seed.a) as session:
            await session.execute(text("SELECT content FROM messages"))


async def test_the_worker_learns_only_whether_an_organization_exists(
    worker_engine: AsyncEngine, app_engine: AsyncEngine, seed: Seed
) -> None:
    factory = create_session_factory(worker_engine)
    for tenant, known in ((seed.a, True), (uuid4(), False), (None, False)):
        async with tenant_session(factory, tenant_id=tenant) as session:
            assert await session.scalar(text("SELECT app_tenant_exists()")) is known
            with pytest.raises(ProgrammingError, match="permission denied"):
                await session.scalar(text("SELECT count(*) FROM organizations"))
    async with app_engine.connect() as connection:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await connection.scalar(text("SELECT app_tenant_exists()"))
