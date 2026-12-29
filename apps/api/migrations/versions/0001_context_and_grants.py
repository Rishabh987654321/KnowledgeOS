"""Tenant context helpers and default grants."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("tenant", "user"):
        op.execute(
            f"CREATE FUNCTION app_{name}_id() RETURNS uuid LANGUAGE sql STABLE AS "
            f"$$ SELECT NULLIF(current_setting('app.{name}_id', true), '')::uuid $$"
        )
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE knowledgeos_owner IN SCHEMA public"
        " GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO knowledgeos_app, knowledgeos_worker"
    )


def downgrade() -> None:
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE knowledgeos_owner IN SCHEMA public"
        " REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM knowledgeos_app, knowledgeos_worker"
    )
    op.execute("DROP FUNCTION app_user_id()")
    op.execute("DROP FUNCTION app_tenant_id()")
