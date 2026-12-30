"""Which phone a sign-in came from, so that one phone can be signed out and emptied."""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sessions", sa.Column("device", sa.String(64)))
    op.create_index("ix_sessions_device", "sessions", ["device"])


def downgrade():
    op.drop_index("ix_sessions_device", "sessions")
    op.drop_column("sessions", "device")
