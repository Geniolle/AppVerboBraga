"""Add the user session version for account-wide credential revocation."""

import sqlalchemy as sa
from alembic import op


revision = "user_session_version01"
down_revision = "mtfase0_12"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("session_version", sa.String(32), server_default="0", nullable=False))


def downgrade() -> None:
    op.drop_column("users", "session_version")
