"""Ratings of answers, and what someone needs to delete their own account."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

# Only while no tenant is chosen, like own_memberships: a person's own rows in every organization,
# also in those they have left.
OWN_ROWS = {
    "conversations": "app_tenant_id() IS NULL AND user_id = app_user_id()",
    "invitations": "app_tenant_id() IS NULL AND EXISTS (SELECT 1 FROM users u"
    " WHERE u.id = app_user_id() AND u.email = invitations.email)",
}


def upgrade() -> None:
    op.execute("""
        CREATE TABLE answer_feedback (
          tenant_id UUID NOT NULL,
          message_id UUID NOT NULL,
          user_id UUID NOT NULL REFERENCES users(id),
          value TEXT NOT NULL CHECK (value IN ('helpful','not_helpful')),
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          PRIMARY KEY (tenant_id, message_id),
          FOREIGN KEY (tenant_id, message_id) REFERENCES messages (tenant_id, id) ON DELETE CASCADE
        )
    """)
    op.execute("CREATE INDEX ON answer_feedback (tenant_id, created_at)")
    op.execute("ALTER TABLE answer_feedback ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE answer_feedback FORCE ROW LEVEL SECURITY")
    # Admins count ratings of chats they can't open. The rows hold no text.
    op.execute(
        "CREATE POLICY tenant_reads ON answer_feedback FOR SELECT"
        " USING (tenant_id = app_tenant_id())"
    )
    # The inner query is under RLS too, so it only finds the author's own answers.
    op.execute(
        "CREATE POLICY own_feedback ON answer_feedback USING (tenant_id = app_tenant_id()"
        " AND user_id = app_user_id()) WITH CHECK (tenant_id = app_tenant_id()"
        " AND user_id = app_user_id()"
        " AND EXISTS (SELECT 1 FROM messages m WHERE m.id = message_id))"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON answer_feedback TO knowledgeos_app")

    op.execute("ALTER TABLE users ADD COLUMN deleted_at TIMESTAMPTZ")
    op.execute("ALTER TABLE organizations DROP CONSTRAINT organizations_status_check")
    op.execute(
        "ALTER TABLE organizations ADD CONSTRAINT organizations_status_check"
        " CHECK (status IN ('active','suspended','deleted'))"
    )
    for table, rule in OWN_ROWS.items():
        for command in ("SELECT", "DELETE"):
            op.execute(
                f"CREATE POLICY own_{table}_{command.lower()} ON {table} FOR {command}"
                f" TO knowledgeos_app USING ({rule})"
            )


def downgrade() -> None:
    for table in OWN_ROWS:
        for command in ("select", "delete"):
            op.execute(f"DROP POLICY own_{table}_{command} ON {table}")
    op.execute("UPDATE organizations SET status = 'suspended' WHERE status = 'deleted'")
    op.execute("ALTER TABLE organizations DROP CONSTRAINT organizations_status_check")
    op.execute(
        "ALTER TABLE organizations ADD CONSTRAINT organizations_status_check"
        " CHECK (status IN ('active','suspended'))"
    )
    op.execute("ALTER TABLE users DROP COLUMN deleted_at")
    op.execute("DROP TABLE answer_feedback")
