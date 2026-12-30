"""Messages between a customer and our people about one invoice."""
import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "invoice_messages", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")), sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id"), nullable=False, index=True), sa.Column("invoice_id", sa.Integer(), sa.ForeignKey("sales_invoices.id"), nullable=False, index=True),
        sa.Column("from_customer", sa.Boolean(), nullable=False, server_default=sa.false()), sa.Column("internal", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("body", sa.String(1000), nullable=False), sa.Column("seen_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_table("invoice_messages")
