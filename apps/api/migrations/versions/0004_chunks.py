"""Sections and searchable chunks, with forced RLS."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SCHEMA = (
    """
    CREATE TABLE parent_sections (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL,
      version_id UUID NOT NULL,
      section_index INTEGER NOT NULL,
      section_path TEXT[] NOT NULL DEFAULT '{}',
      page_start INTEGER,
      page_end INTEGER,
      content TEXT NOT NULL,
      token_count INTEGER NOT NULL,
      UNIQUE (tenant_id, version_id, id),
      UNIQUE (tenant_id, version_id, section_index),
      FOREIGN KEY (tenant_id, version_id) REFERENCES document_versions (tenant_id, id)
        ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE chunks (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL,
      version_id UUID NOT NULL,
      parent_section_id UUID NOT NULL,
      chunk_index INTEGER NOT NULL,
      heading TEXT,
      page_start INTEGER,
      page_end INTEGER,
      content TEXT NOT NULL,
      token_count INTEGER NOT NULL,
      embedding VECTOR(1024) NOT NULL,
      embedding_model TEXT NOT NULL,
      search_vector TSVECTOR GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(heading, '')), 'A') ||
        setweight(to_tsvector('english', content), 'B')
      ) STORED,
      UNIQUE (tenant_id, version_id, chunk_index),
      FOREIGN KEY (tenant_id, version_id) REFERENCES document_versions (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, version_id, parent_section_id)
        REFERENCES parent_sections (tenant_id, version_id, id) ON DELETE CASCADE
    )
    """,
    """
    CREATE INDEX ON chunks USING GIN (search_vector)
    """,
)


def upgrade() -> None:
    for statement in SCHEMA:
        op.execute(statement)
    for table in ("parent_sections", "chunks"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = app_tenant_id())"
            " WITH CHECK (tenant_id = app_tenant_id())"
        )


def downgrade() -> None:
    op.execute("DROP TABLE chunks")
    op.execute("DROP TABLE parent_sections")
