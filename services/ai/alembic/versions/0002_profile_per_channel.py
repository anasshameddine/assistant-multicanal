"""one profile per platform; existing profiles become the general one"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "profiles",
        sa.Column("channel", sa.String(20), nullable=False, server_default="general"),
        schema="ai",
    )
    op.drop_constraint("profiles_pkey", "profiles", schema="ai", type_="primary")
    op.create_primary_key("profiles_pkey", "profiles", ["user_id", "channel"], schema="ai")


def downgrade() -> None:
    op.execute("DELETE FROM ai.profiles WHERE channel <> 'general'")
    op.drop_constraint("profiles_pkey", "profiles", schema="ai", type_="primary")
    op.drop_column("profiles", "channel", schema="ai")
    op.create_primary_key("profiles_pkey", "profiles", ["user_id"], schema="ai")
