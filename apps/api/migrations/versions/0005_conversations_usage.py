"""Usage counters, and conversations that only their author can see, with forced RLS."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

SCHEMA = (
    """
    CREATE TABLE usage_events (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      user_id UUID REFERENCES users(id),
      kind TEXT NOT NULL CHECK (kind IN ('chat','embedding','rerank')),
      provider TEXT NOT NULL,
      model TEXT NOT NULL,
      input_tokens INTEGER NOT NULL DEFAULT 0,
      output_tokens INTEGER NOT NULL DEFAULT 0,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX ON usage_events (tenant_id, created_at)",
    # App-wide counters. No tenant data, so no RLS.
    """
    CREATE TABLE provider_daily_usage (
      provider TEXT NOT NULL,
      model TEXT NOT NULL,
      day DATE NOT NULL,
      requests INTEGER NOT NULL DEFAULT 0,
      tokens BIGINT NOT NULL DEFAULT 0,
      PRIMARY KEY (provider, model, day)
    )
    """,
    """
    CREATE TABLE conversations (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      user_id UUID NOT NULL REFERENCES users(id),
      title TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id)
    )
    """,
    "CREATE INDEX ON conversations (tenant_id, user_id, updated_at DESC)",
    """
    CREATE TABLE messages (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL,
      conversation_id UUID NOT NULL,
      role TEXT NOT NULL CHECK (role IN ('user','assistant')),
      content TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL CHECK (status IN ('streaming','complete','cancelled','failed')),
      citation_status TEXT
        CHECK (citation_status IN ('verified','unverified','insufficient_evidence')),
      model TEXT,
      client_message_id UUID,
      reply_to UUID REFERENCES messages(id) ON DELETE CASCADE,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      UNIQUE (conversation_id, client_message_id),
      FOREIGN KEY (tenant_id, conversation_id) REFERENCES conversations (tenant_id, id)
        ON DELETE CASCADE
    )
    """,
    "CREATE INDEX ON messages (conversation_id, created_at)",
    # A snapshot that must survive reindexing, so there is no foreign key to chunks.
    """
    CREATE TABLE message_citations (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL,
      message_id UUID NOT NULL,
      source_label TEXT NOT NULL,
      document_id UUID NOT NULL,
      version_id UUID NOT NULL,
      chunk_id UUID NOT NULL,
      document_title TEXT NOT NULL,
      heading TEXT,
      page_start INTEGER,
      page_end INTEGER,
      snippet TEXT,
      UNIQUE (message_id, source_label),
      FOREIGN KEY (tenant_id, message_id) REFERENCES messages (tenant_id, id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX ON message_citations (tenant_id, document_id)",
)

POLICIES = {
    ("usage_events", "tenant_isolation"): "tenant_id = app_tenant_id()",
    ("conversations", "own_conversations"): (
        "tenant_id = app_tenant_id() AND user_id = app_user_id()"
    ),
    # The inner queries are under RLS too, so they only find the author's own rows.
    ("messages", "own_messages"): (
        "tenant_id = app_tenant_id()"
        " AND EXISTS (SELECT 1 FROM conversations c WHERE c.id = conversation_id)"
    ),
    ("message_citations", "own_citations"): (
        "tenant_id = app_tenant_id() AND EXISTS (SELECT 1 FROM messages m WHERE m.id = message_id)"
    ),
}


def upgrade() -> None:
    for statement in SCHEMA:
        op.execute(statement)
    for (table, policy), rule in POLICIES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {policy} ON {table} USING ({rule}) WITH CHECK ({rule})")
    # To clear the title and snippet of a deleted document from old answers.
    op.execute(
        "CREATE POLICY worker_scrubs_citations ON message_citations TO knowledgeos_worker"
        " USING (tenant_id = app_tenant_id()) WITH CHECK (tenant_id = app_tenant_id())"
    )


def downgrade() -> None:
    for table in (
        "message_citations",
        "messages",
        "conversations",
        "provider_daily_usage",
        "usage_events",
    ):
        op.execute(f"DROP TABLE {table}")
