"""What deleting documents and finding leftover files needs."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Finds a document's and a version's jobs, and lets a delete remove them without a full scan.
    op.execute(
        "CREATE INDEX ingestion_jobs_document_idx"
        " ON ingestion_jobs (tenant_id, document_id, version_id)"
    )
    # The worker deletes files that belong to no document, but only in organizations it knows.
    # Files of an unknown one may belong to another database. This says yes or no and nothing
    # else, so the worker still can't read organizations or members.
    op.execute("""
        CREATE FUNCTION app_tenant_exists() RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS
        $$ SELECT EXISTS (SELECT 1 FROM public.organizations WHERE id = public.app_tenant_id()) $$
    """)
    op.execute("REVOKE ALL ON FUNCTION app_tenant_exists() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION app_tenant_exists() TO knowledgeos_worker")


def downgrade() -> None:
    op.execute("DROP FUNCTION app_tenant_exists()")
    op.execute("DROP INDEX ingestion_jobs_document_idx")
