from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
from knowledgeos_db import create_session_factory, tenant_session
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

TENANT_A, TENANT_B, USER = uuid4(), uuid4(), uuid4()


async def read_context(session: AsyncSession) -> tuple[int, UUID | None, UUID | None]:
    row = (
        await session.execute(text("SELECT pg_backend_pid(), app_tenant_id(), app_user_id()"))
    ).one()
    return row[0], row[1], row[2]


async def test_context_is_set_inside_the_session(app_engine: AsyncEngine) -> None:
    factory = create_session_factory(app_engine)
    async with tenant_session(factory, user_id=USER, tenant_id=TENANT_A) as session:
        assert (await read_context(session))[1:] == (TENANT_A, USER)


@pytest.mark.parametrize("fail", [False, True], ids=["after commit", "after rollback"])
async def test_context_does_not_leak_on_a_reused_connection(
    app_engine: AsyncEngine, fail: bool
) -> None:
    factory = create_session_factory(app_engine)
    first_pid = 0
    try:
        async with tenant_session(factory, user_id=USER, tenant_id=TENANT_A) as session:
            first_pid = (await read_context(session))[0]
            if fail:
                raise RuntimeError("request failed")
    except RuntimeError:
        assert fail

    # A plain session, so nothing resets the context for us.
    async with factory() as session:
        pid, tenant, user = await read_context(session)
    assert pid == first_pid, "the test must reuse the same connection"
    assert tenant is None
    assert user is None


async def test_omitted_ids_are_empty(app_engine: AsyncEngine) -> None:
    factory = create_session_factory(app_engine)
    async with tenant_session(factory, user_id=USER) as session:
        assert (await read_context(session))[1:] == (None, USER)


@pytest.fixture
async def probe_table(owner_engine: AsyncEngine) -> AsyncIterator[None]:
    """A stand-in tenant table until phase 2 adds real ones, using the documented policy."""
    async with owner_engine.begin() as connection:
        for statement in (
            "DROP TABLE IF EXISTS rls_probe",
            "CREATE TABLE rls_probe (tenant_id uuid NOT NULL)",
            "ALTER TABLE rls_probe ENABLE ROW LEVEL SECURITY",
            "ALTER TABLE rls_probe FORCE ROW LEVEL SECURITY",
            "CREATE POLICY tenant_isolation ON rls_probe USING (tenant_id = app_tenant_id())"
            " WITH CHECK (tenant_id = app_tenant_id())",
            "GRANT SELECT, INSERT ON rls_probe TO knowledgeos_app, knowledgeos_worker",
        ):
            await connection.execute(text(statement))
    yield
    async with owner_engine.begin() as connection:
        await connection.execute(text("DROP TABLE rls_probe"))


@pytest.mark.usefixtures("probe_table")
@pytest.mark.parametrize("role_engine", ["app_engine", "worker_engine"], indirect=True)
async def test_rls_isolates_tenants(role_engine: AsyncEngine) -> None:
    factory = create_session_factory(role_engine)
    count = text("SELECT count(*) FROM rls_probe")
    insert = text("INSERT INTO rls_probe VALUES (:tenant_id)")

    async with tenant_session(factory, tenant_id=TENANT_A) as session:
        await session.execute(insert, {"tenant_id": TENANT_A})
        assert await session.scalar(count) == 1
    async with tenant_session(factory, tenant_id=TENANT_B) as session:
        assert await session.scalar(count) == 0
    async with factory() as session:
        assert await session.scalar(count) == 0
    with pytest.raises(ProgrammingError, match="row-level security"):
        async with tenant_session(factory, tenant_id=TENANT_B) as session:
            await session.execute(insert, {"tenant_id": TENANT_A})


@pytest.mark.usefixtures("probe_table")
async def test_rls_applies_to_the_table_owner(owner_engine: AsyncEngine) -> None:
    with pytest.raises(ProgrammingError, match="row-level security"):
        async with owner_engine.begin() as connection:
            await connection.execute(
                text("INSERT INTO rls_probe VALUES (:tenant_id)"), {"tenant_id": TENANT_A}
            )
