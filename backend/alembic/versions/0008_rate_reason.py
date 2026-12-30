"""A purchase rate that differs from the agreed one carries its reason."""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("purchase_orders", sa.Column("rate_reason", sa.String(500)))


def downgrade():
    op.drop_column("purchase_orders", "rate_reason")
