"""Sales targets for a product segment, and the Sales Coordinator of the specification."""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sales_targets", sa.Column("category_id", sa.Integer, sa.ForeignKey("product_categories.id", name="fk_sales_targets_category_id")))
    op.execute("update roles set name='Sales Coordinator' where key='sales_admin' and name='Sales Admin'")


def downgrade():
    op.execute("update roles set name='Sales Admin' where key='sales_admin' and name='Sales Coordinator'")
    op.drop_column("sales_targets", "category_id")
