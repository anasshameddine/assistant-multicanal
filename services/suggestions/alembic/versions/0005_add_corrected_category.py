"""add category corrected by the user"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "proposals", sa.Column("corrected_category", sa.String(30)), schema="suggestions"
    )


def downgrade() -> None:
    op.drop_column("proposals", "corrected_category", schema="suggestions")
