"""Collections, documents, versions and jobs, with forced RLS."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

SCHEMA = (
    """
    CREATE TABLE collections (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      name TEXT NOT NULL,
      description TEXT,
      visibility TEXT NOT NULL DEFAULT 'org' CHECK (visibility IN ('org','private')),
      created_by UUID NOT NULL REFERENCES users(id),
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id)
    )
    """,
    """
    -- Only shared names are unique. A clash with a private name would reveal that it exists.
    CREATE UNIQUE INDEX collections_shared_name ON collections (tenant_id, lower(name))
      WHERE visibility = 'org'
    """,
    """
    CREATE TABLE collection_members (
      tenant_id UUID NOT NULL,
      collection_id UUID NOT NULL,
      user_id UUID NOT NULL,
      access_level TEXT NOT NULL CHECK (access_level IN ('read','write','manage')),
      PRIMARY KEY (tenant_id, collection_id, user_id),
      FOREIGN KEY (tenant_id, collection_id) REFERENCES collections (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, user_id) REFERENCES organization_members (tenant_id, user_id)
        ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE documents (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL,
      collection_id UUID NOT NULL,
      title TEXT NOT NULL,
      current_version_id UUID,
      uploaded_by UUID NOT NULL REFERENCES users(id),
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      deleted_at TIMESTAMPTZ,
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, collection_id) REFERENCES collections (tenant_id, id)
    )
    """,
    """
    CREATE INDEX ON documents (tenant_id, collection_id)
    """,
    """
    CREATE TABLE document_versions (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL,
      document_id UUID NOT NULL,
      version_number INTEGER NOT NULL,
      original_filename TEXT NOT NULL,
      mime_type TEXT NOT NULL,
      size_bytes BIGINT NOT NULL,
      storage_key TEXT NOT NULL UNIQUE,
      content_hash TEXT,
      page_count INTEGER,
      status TEXT NOT NULL DEFAULT 'pending_upload'
        CHECK (status IN ('pending_upload','queued','processing','ready','failed')),
      error_code TEXT,
      uploaded_by UUID NOT NULL REFERENCES users(id),
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      UNIQUE (tenant_id, document_id, id),
      UNIQUE (tenant_id, document_id, version_number),
      FOREIGN KEY (tenant_id, document_id) REFERENCES documents (tenant_id, id) ON DELETE CASCADE
    )
    """,
    """
    -- the active version must belong to this same document
    ALTER TABLE documents ADD CONSTRAINT documents_current_version_fk
      FOREIGN KEY (tenant_id, id, current_version_id)
      REFERENCES document_versions (tenant_id, document_id, id) DEFERRABLE INITIALLY DEFERRED
    """,
    """
    CREATE TABLE ingestion_jobs (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL,
      document_id UUID NOT NULL,
      version_id UUID,                       -- null for delete jobs
      kind TEXT NOT NULL CHECK (kind IN ('ingest','reindex','delete')),
      status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued','running','succeeded','dead')),
      stage TEXT,
      attempt_count INTEGER NOT NULL DEFAULT 0,
      max_attempts INTEGER NOT NULL DEFAULT 5,
      run_after TIMESTAMPTZ NOT NULL DEFAULT now(),
      lease_expires_at TIMESTAMPTZ,
      last_error_code TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      finished_at TIMESTAMPTZ,
      CHECK ((kind = 'delete') = (version_id IS NULL)),
      FOREIGN KEY (tenant_id, document_id) REFERENCES documents (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, document_id, version_id)
        REFERENCES document_versions (tenant_id, document_id, id) ON DELETE CASCADE
    )
    """,
    """
    -- at most one live job per version, and one live delete per document
    CREATE UNIQUE INDEX ingestion_jobs_live_version ON ingestion_jobs (version_id)
      WHERE status IN ('queued','running') AND version_id IS NOT NULL
    """,
    """
    CREATE UNIQUE INDEX ingestion_jobs_live_delete ON ingestion_jobs (document_id)
      WHERE status IN ('queued','running') AND kind = 'delete'
    """,
    """
    CREATE INDEX ingestion_jobs_claim ON ingestion_jobs (run_after)
      WHERE status IN ('queued','running')
    """,
)

TABLES = (
    "collections",
    "collection_members",
    "documents",
    "document_versions",
    "ingestion_jobs",
)

WORKER_POLICIES = (
    # The worker claims jobs from any tenant.
    """
    CREATE POLICY worker_claims_jobs ON ingestion_jobs TO knowledgeos_worker
      USING (true) WITH CHECK (true)
    """,
    # It also finds unfinished uploads in any tenant, and only those, to clean up abandoned ones.
    """
    CREATE POLICY worker_finds_unfinished_uploads ON document_versions
      FOR SELECT TO knowledgeos_worker USING (status = 'pending_upload')
    """,
)


def upgrade() -> None:
    for statement in SCHEMA:
        op.execute(statement)
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = app_tenant_id())"
            " WITH CHECK (tenant_id = app_tenant_id())"
        )
    for statement in WORKER_POLICIES:
        op.execute(statement)


def downgrade() -> None:
    op.execute("ALTER TABLE documents DROP CONSTRAINT documents_current_version_fk")
    for table in (
        "ingestion_jobs",
        "document_versions",
        "documents",
        "collection_members",
        "collections",
    ):
        op.execute(f"DROP TABLE {table}")
