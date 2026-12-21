"""create connected_accounts table"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "connected_accounts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("external_id", sa.String(320), nullable=False),
        sa.Column("label", sa.String(320), nullable=False),
        sa.Column("credentials_encrypted", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("user_id", "channel", "external_id", name="uq_account_user_channel_external"),
        schema="channels",
    )
    op.create_index("ix_connected_accounts_user_id", "connected_accounts", ["user_id"], schema="channels")


def downgrade() -> None:
    op.drop_index("ix_connected_accounts_user_id", table_name="connected_accounts", schema="channels")
    op.drop_table("connected_accounts", schema="channels")
