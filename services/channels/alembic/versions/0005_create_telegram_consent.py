"""create telegram consent settings and requests"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def _account() -> list:
    return [
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["channels.connected_accounts.id"], ondelete="CASCADE"),
    ]


def upgrade() -> None:
    op.create_table(
        "telegram_consent_settings",
        *_account(),
        sa.Column("auto", sa.Boolean(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("account_id"),
        schema="channels",
    )
    op.create_table(
        "telegram_requests",
        *_account(),
        sa.Column("chat_id", sa.BigInteger(), nullable=False, autoincrement=False),
        sa.Column("first_id", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("account_id", "chat_id"),
        schema="channels",
    )


def downgrade() -> None:
    op.drop_table("telegram_requests", schema="channels")
    op.drop_table("telegram_consent_settings", schema="channels")
