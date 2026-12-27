"""create the reply rules learned from the user's ratings"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reply_rules",
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("channel", sa.String(20), primary_key=True),
        sa.Column("tags", sa.JSON(), nullable=False),
        schema="ai",
    )


def downgrade() -> None:
    op.drop_table("reply_rules", schema="ai")
