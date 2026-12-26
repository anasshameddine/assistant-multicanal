"""add attachment names"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "proposals",
        sa.Column("attachments", sa.JSON(), nullable=False, server_default="[]"),
        schema="suggestions",
    )


def downgrade() -> None:
    op.drop_column("proposals", "attachments", schema="suggestions")
