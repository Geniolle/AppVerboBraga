"""Aparelhos com o app ligado (mobile_sessions).

So estrutura, sem dados. Guarda o hash do token de renovacao, nunca o token.

Revision ID: mobile_sessions01
Revises: entity_login_directory02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "mobile_sessions01"
down_revision = "entity_login_directory02"
branch_labels = None
depends_on = None

TABLE = "mobile_sessions"


def _has_table() -> bool:
    if context.is_offline_mode():
        return False
    return TABLE in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _has_table():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_user_id", sa.BigInteger(), nullable=False),
        sa.Column("session_version", sa.String(32), nullable=False),
        sa.Column("credential_version", sa.String(64), nullable=False),
        sa.Column("entity_credential_version", sa.String(64), nullable=False),
        sa.Column("refresh_hash", sa.String(64), nullable=False),
        sa.Column("previous_refresh_hash", sa.String(64), nullable=True),
        sa.Column("rotated_at", sa.BigInteger(), nullable=False),
        sa.Column("device_name", sa.String(80), nullable=False, server_default=sa.text("''")),
        sa.Column("platform", sa.String(20), nullable=False, server_default=sa.text("''")),
        sa.Column("app_version", sa.String(20), nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Column("last_seen_at", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.BigInteger(), nullable=False),
        sa.Column("revoked_at", sa.BigInteger(), nullable=True),
    )
    op.create_index("ix_mobile_sessions_user_id", TABLE, ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_mobile_sessions_user_id", table_name=TABLE)
    op.drop_table(TABLE)
