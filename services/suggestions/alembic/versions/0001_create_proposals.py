"""create proposals table"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "proposals",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("external_id", sa.String(64), nullable=False),
        sa.Column("thread_id", sa.String(128)),
        sa.Column("message_id_header", sa.Text()),
        sa.Column("sender", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("urgency", sa.String(10), nullable=False),
        sa.Column("needs_reply", sa.Boolean(), nullable=False),
        sa.Column("suspicious", sa.Boolean(), nullable=False),
        sa.Column("uncertain", sa.Boolean(), nullable=False),
        sa.Column("proposed_reply", sa.Text()),
        sa.Column("model", sa.String(100)),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("final_text", sa.Text()),
        sa.Column("correlation_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("account_id", "external_id", name="uq_proposal_message"),
        schema="suggestions",
    )
    op.create_index("ix_proposals_user_id", "proposals", ["user_id"], schema="suggestions")
    op.create_index("ix_proposals_status", "proposals", ["status"], schema="suggestions")


def downgrade() -> None:
    op.drop_table("proposals", schema="suggestions")
