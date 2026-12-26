"""add google login columns"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("users", "password_hash", existing_type=sa.String(255), nullable=True, schema="auth")
    op.add_column("users", sa.Column("google_sub", sa.String(64), nullable=True), schema="auth")
    op.add_column("users", sa.Column("login_code_hash", sa.String(64), nullable=True), schema="auth")
    op.add_column("users", sa.Column("login_code_expires_at", sa.DateTime(timezone=True), nullable=True), schema="auth")
    op.create_index("ix_users_google_sub", "users", ["google_sub"], unique=True, schema="auth")


def downgrade() -> None:
    op.drop_index("ix_users_google_sub", table_name="users", schema="auth")
    op.drop_column("users", "login_code_expires_at", schema="auth")
    op.drop_column("users", "login_code_hash", schema="auth")
    op.drop_column("users", "google_sub", schema="auth")
    op.execute("DELETE FROM auth.users WHERE password_hash IS NULL")
    op.alter_column("users", "password_hash", existing_type=sa.String(255), nullable=False, schema="auth")
