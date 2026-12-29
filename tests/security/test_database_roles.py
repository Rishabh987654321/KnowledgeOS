import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

RUNTIME_ENGINES = ["app_engine", "worker_engine"]
ENGINES = [*RUNTIME_ENGINES, "owner_engine"]


@pytest.mark.parametrize("role_engine", ENGINES, indirect=True)
async def test_role_cannot_bypass_rls(
    role_engine: AsyncEngine, request: pytest.FixtureRequest
) -> None:
    async with role_engine.connect() as connection:
        row = (
            await connection.execute(
                text(
                    "SELECT rolname, rolsuper, rolbypassrls, rolcreaterole FROM pg_roles"
                    " WHERE rolname = current_user"
                )
            )
        ).one()
    name = request.node.callspec.params["role_engine"].removesuffix("_engine")
    assert row.rolname == f"knowledgeos_{name}"
    assert not row.rolsuper
    assert not row.rolbypassrls
    assert not row.rolcreaterole


@pytest.mark.parametrize("role_engine", RUNTIME_ENGINES, indirect=True)
async def test_runtime_roles_own_nothing_and_cannot_create(
    role_engine: AsyncEngine,
) -> None:
    async with role_engine.connect() as connection:
        owned = await connection.scalar(
            text(
                "SELECT count(*) FROM pg_class"
                " WHERE relowner = (SELECT oid FROM pg_roles WHERE rolname = current_user)"
            )
        )
        assert owned == 0
        with pytest.raises(ProgrammingError, match="permission denied"):
            await connection.execute(text("CREATE TABLE public.should_fail (id int)"))


@pytest.mark.parametrize("role_engine", RUNTIME_ENGINES, indirect=True)
async def test_runtime_roles_cannot_touch_migration_state(
    role_engine: AsyncEngine,
) -> None:
    async with role_engine.connect() as connection:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await connection.execute(text("DELETE FROM alembic_version"))


async def tables_without_forced_rls(connection: AsyncConnection) -> list[str]:
    result = await connection.scalars(
        text(
            "SELECT c.relname FROM pg_class c"
            " JOIN pg_namespace n ON n.oid = c.relnamespace"
            " JOIN pg_attribute a ON a.attrelid = c.oid"
            " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')"
            " AND a.attname = 'tenant_id' AND NOT a.attisdropped"
            " AND NOT (c.relrowsecurity AND c.relforcerowsecurity) ORDER BY 1"
        )
    )
    return list(result)


async def test_every_tenant_table_forces_rls(owner_engine: AsyncEngine) -> None:
    async with owner_engine.connect() as connection:
        assert await tables_without_forced_rls(connection) == []


async def test_forced_rls_check_catches_a_bad_table(owner_engine: AsyncEngine) -> None:
    async with owner_engine.connect() as connection:
        await connection.execute(text("CREATE TABLE unsafe_probe (tenant_id uuid)"))
        assert await tables_without_forced_rls(connection) == ["unsafe_probe"]
        await connection.execute(text("ALTER TABLE unsafe_probe ENABLE ROW LEVEL SECURITY"))
        assert await tables_without_forced_rls(connection) == ["unsafe_probe"]
        await connection.execute(text("ALTER TABLE unsafe_probe FORCE ROW LEVEL SECURITY"))
        assert await tables_without_forced_rls(connection) == []
        await connection.rollback()
