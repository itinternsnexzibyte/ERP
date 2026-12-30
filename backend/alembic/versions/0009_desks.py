"""Dashboards D7 to D13: count reasons, dated incentive rules with slabs, and the workings kept with each incentive."""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("stock_audit_items", sa.Column("reason", sa.String(300)))
    op.add_column("stock_adjustments", sa.Column("reverses_id", sa.Integer(), sa.ForeignKey("stock_adjustments.id"), index=True))
    op.create_index("ix_ledger_place", "stock_ledger", ["product_id", "warehouse_id", "at"])
    for c in (sa.Column("basis", sa.String(20), nullable=False, server_default="revenue"), sa.Column("slabs", sa.dialects.postgresql.JSONB()), sa.Column("starts_on", sa.Date()), sa.Column("ends_on", sa.Date()),
              sa.Column("version", sa.Integer(), nullable=False, server_default="1"), sa.Column("root_id", sa.Integer(), sa.ForeignKey("incentive_rules.id"), index=True),
              sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id"), index=True), sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id"), index=True)):
        op.add_column("incentive_rules", c)
    op.add_column("incentive_runs", sa.Column("work", sa.dialects.postgresql.JSONB()))
    op.add_column("incentive_runs", sa.Column("payroll_id", sa.Integer(), sa.ForeignKey("records.id"), index=True))
    op.add_column("sales_targets", sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id"), index=True))
    op.add_column("sales_targets", sa.Column("brand", sa.String(80)))
    for c in (sa.Column("qty", sa.Numeric(14, 3)), sa.Column("campaign_id", sa.Integer(), sa.ForeignKey("records.id"), index=True), sa.Column("telecaller_id", sa.Integer(), sa.ForeignKey("users.id"), index=True), sa.Column("external_id", sa.String(120), index=True)):
        op.add_column("leads", c)
    # Auditors who already worked here keep their access, with this and the last financial year. From now on it has to be given
    op.execute("""insert into records (company_id, kind, no, status, title, user_id, data, created_at) select p.company_id, 'audit_grant', 'AG/'||p.user_id, 'active', u.name||': kept from before', p.user_id,
                    jsonb_build_object('access','internal','years',jsonb_build_array((y-1)||'-'||lpad((y%100)::text,2,'0'), y||'-'||lpad(((y+1)%100)::text,2,'0')),'parts','["books","gst","tds","bank","sales","purchase","stock","people","trail"]'::jsonb), now()
                  from employee_profiles p join roles r on r.id=p.role_id and r.key='auditor' join users u on u.id=p.user_id cross join (select extract(year from current_date - interval '3 months')::int y) d""")
    # Spend that was entered before approval existed counts as it did
    op.execute("update records set status='approved' where kind='spend' and status='recorded'")
    # A channel is called connected only after a real event came in
    op.execute("update records set status=case when data->>'how'='import' then 'by_file' else 'not_connected' end where kind='connector' and status='connected'")
    # Incentives go to the manager, then HR, then Accounts. Only where the first default, the owner alone, was never changed
    op.execute("""with old as (delete from approval_rules r using roles o where o.id=r.role_id and o.key='owner' and r.doc_type='incentive' and r.level=1 and r.min_value=0
                    and (select count(*) from approval_rules x where x.company_id=r.company_id and x.doc_type='incentive')=1 and not exists (select 1 from approval_requests q where q.company_id=r.company_id and q.doc_type='incentive' and q.status='pending') returning r.company_id)
                  insert into approval_rules (company_id, doc_type, level, min_value, role_id, active, created_at) select old.company_id, 'incentive', v.level, 0, o.id, true, now() from old
                  cross join (values (1,'sales_manager'),(2,'hr_manager'),(3,'accounts_manager')) v(level, key) join roles o on o.key=v.key""")


def downgrade():
    for c in ("external_id", "telecaller_id", "campaign_id", "qty"):
        op.drop_column("leads", c)
    op.drop_column("sales_targets", "brand")
    op.drop_column("sales_targets", "customer_id")
    op.drop_column("incentive_runs", "payroll_id")
    op.drop_column("incentive_runs", "work")
    for c in ("team_id", "role_id", "root_id", "version", "ends_on", "starts_on", "slabs", "basis"):
        op.drop_column("incentive_rules", c)
    op.drop_index("ix_ledger_place", "stock_ledger")
    op.drop_column("stock_adjustments", "reverses_id")
    op.drop_column("stock_audit_items", "reason")
