"""create telegram chats with consent date"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telegram_chats",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False, autoincrement=False),
        sa.Column("last_id", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("account_id", "chat_id"),
        sa.ForeignKeyConstraint(["account_id"], ["channels.connected_accounts.id"], ondelete="CASCADE"),
        schema="channels",
    )


def downgrade() -> None:
    op.drop_table("telegram_chats", schema="channels")
