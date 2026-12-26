"""add name of the file sent with a reply"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "proposals", sa.Column("reply_attachment", sa.String(200)), schema="suggestions"
    )


def downgrade() -> None:
    op.drop_column("proposals", "reply_attachment", schema="suggestions")
