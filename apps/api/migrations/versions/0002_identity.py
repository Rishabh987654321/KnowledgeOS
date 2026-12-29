"""Users, organizations, members, invitations, domains and audit logs, with forced RLS."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TABLES = (
    """
    CREATE TABLE users (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      auth_subject TEXT NOT NULL UNIQUE,
      email TEXT NOT NULL,
      display_name TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE organizations (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      name TEXT NOT NULL,
      slug TEXT NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]([a-z0-9-]{1,38}[a-z0-9])$'),
      status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended')),
      plan TEXT NOT NULL DEFAULT 'free',
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE organization_members (
      tenant_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      user_id UUID NOT NULL REFERENCES users(id),
      role TEXT NOT NULL CHECK (role IN ('owner','admin','member','viewer')),
      status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended')),
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      PRIMARY KEY (tenant_id, user_id)
    )
    """,
    """
    CREATE INDEX ON organization_members (user_id)
    """,
    """
    CREATE TABLE invitations (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      email TEXT NOT NULL,
      role TEXT NOT NULL CHECK (role IN ('admin','member','viewer')),
      token_hash TEXT NOT NULL UNIQUE,
      invited_by UUID NOT NULL REFERENCES users(id),
      expires_at TIMESTAMPTZ NOT NULL,
      accepted_at TIMESTAMPTZ,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE tenant_domains (
      hostname TEXT PRIMARY KEY,
      tenant_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      type TEXT NOT NULL CHECK (type IN ('platform','custom')),
      verified_at TIMESTAMPTZ
    )
    """,
    """
    CREATE TABLE audit_logs (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      tenant_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      actor_id UUID REFERENCES users(id),
      action TEXT NOT NULL,
      target_type TEXT,
      target_id UUID,
      metadata JSONB NOT NULL DEFAULT '{}',
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX ON audit_logs (tenant_id, created_at DESC)
    """,
    """
    REVOKE UPDATE, DELETE ON audit_logs FROM knowledgeos_app, knowledgeos_worker
    """,
)

STANDARD_POLICY = ("organization_members", "invitations", "tenant_domains", "audit_logs")

POLICIES = (
    # Before a tenant is chosen, a user sees only their own memberships and organizations.
    """
    CREATE POLICY own_memberships ON organization_members FOR SELECT
      USING (user_id = app_user_id() AND status = 'active')
    """,
    """
    CREATE POLICY current_org ON organizations
      USING (id = app_tenant_id()) WITH CHECK (id = app_tenant_id())
    """,
    """
    CREATE POLICY own_orgs ON organizations FOR SELECT
      USING (EXISTS (SELECT 1 FROM organization_members m
                     WHERE m.tenant_id = organizations.id AND m.user_id = app_user_id()
                       AND m.status = 'active'))
    """,
    # Lets the availability check see one row: the one with exactly the slug being asked about.
    """
    CREATE POLICY slug_lookup ON organizations FOR SELECT
      USING (slug = NULLIF(current_setting('app.slug_lookup', true), ''))
    """,
    # An invitee can find exactly the invitation whose token they hold.
    """
    CREATE POLICY invitation_by_token ON invitations FOR SELECT
      USING (token_hash = NULLIF(current_setting('app.invite_token_hash', true), ''))
    """,
)


def upgrade() -> None:
    for statement in TABLES:
        op.execute(statement)
    for table in (*STANDARD_POLICY, "organizations"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    for table in STANDARD_POLICY:
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = app_tenant_id())"
            " WITH CHECK (tenant_id = app_tenant_id())"
        )
    for statement in POLICIES:
        op.execute(statement)


def downgrade() -> None:
    # This policy reads organization_members, so it has to go first.
    op.execute("DROP POLICY own_orgs ON organizations")
    for table in ("audit_logs", "tenant_domains", "invitations", "organization_members"):
        op.execute(f"DROP TABLE {table}")
    op.execute("DROP TABLE organizations")
    op.execute("DROP TABLE users")
