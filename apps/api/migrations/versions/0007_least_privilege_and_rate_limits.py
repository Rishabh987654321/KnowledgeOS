"""Each role keeps only the rights its code uses, and a counter for how often people do things."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

ALL = "SELECT, INSERT, UPDATE, DELETE"
DEFAULTS = "ALTER DEFAULT PRIVILEGES FOR ROLE knowledgeos_owner IN SCHEMA public"
BOTH = "knowledgeos_app, knowledgeos_worker"

# The worker opens untrusted files, so it gets nothing about people, teams or conversations.
WORKER = {
    "ingestion_jobs": "SELECT, UPDATE",
    "documents": "SELECT, UPDATE, DELETE",
    "document_versions": "SELECT, UPDATE, DELETE",
    "parent_sections": "SELECT, INSERT, DELETE",
    "chunks": "SELECT, INSERT, DELETE",
    "message_citations": "SELECT, UPDATE",
    "usage_events": "INSERT",
    "provider_daily_usage": "SELECT, INSERT, UPDATE",
}
WORKER_NOTHING = (
    *("users", "organizations", "organization_members", "invitations", "tenant_domains"),
    *("audit_logs", "collections", "collection_members", "conversations", "messages"),
)
APP_LOSES = {
    "users": "DELETE",
    "organizations": "DELETE",
    "tenant_domains": "INSERT, UPDATE, DELETE",
    "ingestion_jobs": "UPDATE, DELETE",
    "parent_sections": "INSERT, UPDATE, DELETE",
    "chunks": "INSERT, UPDATE, DELETE",
    "provider_daily_usage": "DELETE",
}


def upgrade() -> None:
    # From now on a new table is closed until its migration opens it.
    op.execute(f"{DEFAULTS} REVOKE {ALL} ON TABLES FROM {BOTH}")
    for table in (*WORKER, *WORKER_NOTHING):
        op.execute(f"REVOKE {ALL} ON {table} FROM knowledgeos_worker")
    for table, rights in WORKER.items():
        op.execute(f"GRANT {rights} ON {table} TO knowledgeos_worker")
    for table, rights in APP_LOSES.items():
        op.execute(f"REVOKE {rights} ON {table} FROM knowledgeos_app")
    # It looks at messages, which the worker can no longer read. The worker has its own policy.
    op.execute(
        "ALTER POLICY own_citations ON message_citations TO knowledgeos_app, knowledgeos_owner"
    )

    op.execute("""
        CREATE TABLE rate_limits (
          user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          action TEXT NOT NULL,
          window_start TIMESTAMPTZ NOT NULL DEFAULT now(),
          count INTEGER NOT NULL DEFAULT 1,
          PRIMARY KEY (user_id, action)
        )
    """)
    op.execute("ALTER TABLE rate_limits ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE rate_limits FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY own_limits ON rate_limits USING (user_id = app_user_id())"
        " WITH CHECK (user_id = app_user_id())"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON rate_limits TO knowledgeos_app")


def downgrade() -> None:
    op.execute("DROP TABLE rate_limits")
    op.execute("ALTER POLICY own_citations ON message_citations TO PUBLIC")
    for table, rights in APP_LOSES.items():
        op.execute(f"GRANT {rights} ON {table} TO knowledgeos_app")
    for table in (*WORKER, *WORKER_NOTHING):
        rights = "SELECT, INSERT" if table == "audit_logs" else ALL
        op.execute(f"GRANT {rights} ON {table} TO knowledgeos_worker")
    op.execute(f"{DEFAULTS} GRANT {ALL} ON TABLES TO {BOTH}")
