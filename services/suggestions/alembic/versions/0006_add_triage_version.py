"""add the triage version used for each proposal"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("proposals", sa.Column("triage_version", sa.String(20)), schema="suggestions")


def downgrade() -> None:
    op.drop_column("proposals", "triage_version", schema="suggestions")
