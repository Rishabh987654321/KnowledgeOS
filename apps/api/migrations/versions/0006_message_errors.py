"""Why an answer failed, and when it last changed, so one left behind by a crash can be spotted."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE messages ADD COLUMN error_code TEXT")
    op.execute("ALTER TABLE messages ADD COLUMN updated_at TIMESTAMPTZ NOT NULL DEFAULT now()")


def downgrade() -> None:
    op.execute("ALTER TABLE messages DROP COLUMN updated_at")
    op.execute("ALTER TABLE messages DROP COLUMN error_code")
