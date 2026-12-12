"""Store shared authentication attempt limits."""

import sqlalchemy as sa
from alembic import op


revision = "auth_attempt_buckets01"
down_revision = "user_session_version01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auth_attempt_buckets",
        sa.Column("bucket_key", sa.String(64), primary_key=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_auth_attempt_buckets_expires_at", "auth_attempt_buckets", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_auth_attempt_buckets_expires_at", table_name="auth_attempt_buckets")
    op.drop_table("auth_attempt_buckets")
