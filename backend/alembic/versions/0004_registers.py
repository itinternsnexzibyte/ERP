"""Registers for every remaining module, the owner's daily figures, dealer logins, and bills without a sales order."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("employee_profiles", sa.Column("customer_id", sa.Integer, sa.ForeignKey("customers.id", name="fk_employee_profiles_customer_id")))
    op.create_index("ix_employee_profiles_customer_id", "employee_profiles", ["customer_id"])
    op.add_column("employee_profiles", sa.Column("wants", sa.String(20)))
    op.add_column("sales_invoices", sa.Column("kind", sa.String(12), nullable=False, server_default="goods"))
    op.add_column("sales_invoices", sa.Column("memo", sa.String(300)))
    op.add_column("sales_invoices", sa.Column("tax_rate", sa.Numeric(5, 2), nullable=False, server_default="0"))
    op.alter_column("sales_invoices", "order_id", nullable=True)
    op.alter_column("journal_lines", "account", type_=sa.String(80))
    stamp = lambda n: sa.Column(n, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
    link = lambda n, t: sa.Column(n, sa.Integer, sa.ForeignKey(f"{t}.id", name=f"fk_records_{n}"), index=True)
    op.create_table(
        "records", sa.Column("id", sa.Integer, primary_key=True), sa.Column("kind", sa.String(40), nullable=False), sa.Column("no", sa.String(40), nullable=False), sa.Column("title", sa.String(300)),
        sa.Column("status", sa.String(30), nullable=False, index=True), link("customer_id", "customers"), link("supplier_id", "suppliers"), link("product_id", "products"), link("user_id", "users"),
        link("warehouse_id", "warehouses"), link("parent_id", "records"), link("invoice_id", "sales_invoices"), sa.Column("on_date", sa.Date), sa.Column("due_on", sa.Date), sa.Column("qty", sa.Numeric(16, 3)),
        sa.Column("amount", sa.Numeric(16, 2)), sa.Column("data", JSONB, nullable=False), sa.Column("dedupe", sa.String(200)), sa.Column("posted_at", sa.DateTime(timezone=True)),
        stamp("created_at"), stamp("updated_at"), sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id", name="fk_records_created_by")), sa.Column("updated_by", sa.Integer, sa.ForeignKey("users.id", name="fk_records_updated_by")),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id", name="fk_records_company_id"), nullable=False, index=True),
        sa.UniqueConstraint("company_id", "kind", "no", name="uq_records_company_id_kind_no"), sa.UniqueConstraint("company_id", "kind", "dedupe", name="uq_records_company_id_kind_dedupe"))
    op.create_index("ix_records_find", "records", ["company_id", "kind", "status"])
    op.create_table(
        "day_reports", sa.Column("id", sa.Integer, primary_key=True), sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id", name="fk_day_reports_company_id"), nullable=False, index=True),
        sa.Column("on_day", sa.Date, nullable=False), sa.Column("made_at", sa.DateTime(timezone=True), nullable=False), sa.Column("data", JSONB, nullable=False),
        sa.UniqueConstraint("company_id", "on_day", name="uq_day_reports_company_id_on_day"))


def downgrade():
    raise RuntimeError("Restore a backup instead of removing the registers.")
