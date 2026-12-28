"""Product photos."""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("products", sa.Column("photo", sa.String(16)))
    op.create_table("product_photos", sa.Column("id", sa.Integer, primary_key=True), sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id"), nullable=False, unique=True), sa.Column("data", sa.LargeBinary, nullable=False))


def downgrade():
    op.drop_table("product_photos")
    op.drop_column("products", "photo")
