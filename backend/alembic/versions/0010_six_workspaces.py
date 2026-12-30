"""The six connected workspaces: PAN and GSTIN where they were missing, product variants, quantities a supplier confirmed, merged customers."""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

NEW = {
    "customers": [sa.Column("pan", sa.String(12)), sa.Column("merged_into_id", sa.Integer(), sa.ForeignKey("customers.id"), index=True), sa.Column("territory", sa.String(80), index=True)],
    "price_lists": [sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id"), index=True)],
    "leads": [sa.Column("gstin", sa.String(20), index=True)],
    "suppliers": [sa.Column("pan", sa.String(12)), sa.Column("categories", sa.String(300))],
    "products": [sa.Column("parent_id", sa.Integer(), sa.ForeignKey("products.id"), index=True), sa.Column("variant", sa.String(80)), sa.Column("warehouse_id", sa.Integer(), sa.ForeignKey("warehouses.id"), index=True)],
    "purchase_order_items": [sa.Column("confirmed_qty", sa.Numeric(14, 3))],
}


def upgrade():
    for table, cols in NEW.items():
        for c in cols:
            op.add_column(table, c)
    # Returns entered before they needed approval can be posted as before
    op.execute("update sales_returns set status='approved' where status='draft'")


def downgrade():
    op.execute("update sales_returns set status='draft' where status='approved'")
    for table, cols in reversed(NEW.items()):
        for c in reversed(cols):
            op.drop_column(table, c.name)
