"""create quote settings"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quote_settings",
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("last_number", sa.Integer(), nullable=False, server_default="0"),
        schema="suggestions",
    )


def downgrade() -> None:
    op.drop_table("quote_settings", schema="suggestions")
