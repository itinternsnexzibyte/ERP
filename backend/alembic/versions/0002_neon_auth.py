"""Link an ERP user to their Neon Auth account."""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("neon_id", sa.String(80)))
    op.create_unique_constraint("uq_users_neon_id", "users", ["neon_id"])


def downgrade():
    op.drop_constraint("uq_users_neon_id", "users")
    op.drop_column("users", "neon_id")
