"""A quotation goes to the customer by e-mail with its PDF, and the customer confirms it from there."""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("quotations", sa.Column("confirm_key", sa.String(64)))
    op.create_index("ix_quotations_confirm_key", "quotations", ["confirm_key"], unique=True)
    for c in (sa.Column("html", sa.Text()), sa.Column("reply_to", sa.String(200)), sa.Column("file_name", sa.String(200)), sa.Column("file", sa.LargeBinary()),
              sa.Column("tell_id", sa.Integer(), sa.ForeignKey("users.id", name="fk_outbox_messages_tell_id")), sa.Column("link", sa.String(200))):
        op.add_column("outbox_messages", c)


def downgrade():
    for c in ("link", "tell_id", "file", "file_name", "reply_to", "html"):
        op.drop_column("outbox_messages", c)
    op.drop_index("ix_quotations_confirm_key", "quotations")
    op.drop_column("quotations", "confirm_key")
