"""add the user's rating of each proposed reply"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("prompt_version", sa.String(16)),
    ("rating", sa.Integer()),
    ("feedback_tags", sa.JSON()),
    ("feedback_comment", sa.String(500)),
    ("rated_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    for name, kind in _COLUMNS:
        op.add_column("proposals", sa.Column(name, kind), schema="suggestions")


def downgrade() -> None:
    for name, _ in reversed(_COLUMNS):
        op.drop_column("proposals", name, schema="suggestions")
