"""Messages from the public contact form."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE contact_messages (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          name TEXT NOT NULL,
          email TEXT NOT NULL,
          topic TEXT NOT NULL CHECK (topic IN ('question','problem','privacy','other')),
          message TEXT NOT NULL CHECK (char_length(message) <= 4000),
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX contact_messages_created_at_idx ON contact_messages (created_at)")
    op.execute("ALTER TABLE contact_messages ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE contact_messages FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY owner_only ON contact_messages TO knowledgeos_owner"
        " USING (true) WITH CHECK (true)"
    )
    # The form needs no account, so the API gets no right to the table: it can add a message
    # through this function, within the limits, and can never read one.
    op.execute("""
        CREATE FUNCTION add_contact_message(
          sender_name TEXT, sender_email TEXT, about TEXT, body TEXT,
          per_address_day INTEGER, per_hour INTEGER
        ) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        BEGIN
          PERFORM pg_advisory_xact_lock(hashtext('contact_messages'));
          IF (SELECT count(*) FROM public.contact_messages
              WHERE created_at > now() - interval '1 hour') >= per_hour
          OR (SELECT count(*) FROM public.contact_messages
              WHERE created_at > now() - interval '1 day' AND email = sender_email)
             >= per_address_day
          THEN RETURN false;
          END IF;
          INSERT INTO public.contact_messages (name, email, topic, message)
          VALUES (sender_name, sender_email, about, body);
          RETURN true;
        END $$
    """)
    signature = "add_contact_message(TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER)"
    op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO knowledgeos_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION add_contact_message(TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER)")
    op.execute("DROP TABLE contact_messages")
