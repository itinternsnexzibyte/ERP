"""First version of the whole schema. The SQL is frozen in 0001_initial.sql so later model edits cannot change it."""
import pathlib

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APPEND_ONLY = """
create or replace function refuse_change() returns trigger language plpgsql as $$
begin
  raise exception '% rows can never be changed or removed. Post a correcting entry instead.', tg_table_name using errcode = 'integrity_constraint_violation';
end $$;
create trigger stock_ledger_append_only before update or delete on stock_ledger for each row execute function refuse_change();
create trigger audit_logs_append_only before update or delete on audit_logs for each row execute function refuse_change();
create trigger journal_lines_append_only before update or delete on journal_lines for each row execute function refuse_change();
"""


def upgrade():
    raw = op.get_bind().connection.cursor()
    raw.execute(pathlib.Path(__file__).with_suffix(".sql").read_text(encoding="utf8"))
    raw.execute(APPEND_ONLY)


def downgrade():
    raise RuntimeError("Restore a backup instead of removing the whole schema.")
