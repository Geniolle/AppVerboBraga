"""App móvel: tokens de notificação push e controlo de envios repetidos.

Idempotente. Regras: docs/specs/notificacoes-push-v1.md.

Revision ID: mobilepush01
Revises: livraria06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "mobilepush01"
down_revision = "livraria06"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("mobile_push_devices"):
        op.create_table(
            "mobile_push_devices",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "session_id", sa.String(32), sa.ForeignKey("mobile_sessions.id", ondelete="CASCADE"),
                nullable=False, unique=True,
            ),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("expo_token", sa.String(200), nullable=False, unique=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.BigInteger(), nullable=False),
            sa.Column("updated_at", sa.BigInteger(), nullable=False),
        )
        op.create_index("ix_mobile_push_devices_user_id", "mobile_push_devices", ["user_id"])

    if not _has_table("mobile_push_sends"):
        op.create_table(
            "mobile_push_sends",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id", ondelete="CASCADE"), nullable=False),
            sa.Column("dedup_key", sa.String(160), nullable=False),
            sa.Column("sent_at", sa.BigInteger(), nullable=False),
            sa.Column("message_id", sa.String(64)),
            sa.UniqueConstraint("user_id", "dedup_key", name="uq_mobile_push_sends_user_dedup"),
        )


def downgrade() -> None:
    op.drop_table("mobile_push_sends")
    op.drop_index("ix_mobile_push_devices_user_id", table_name="mobile_push_devices")
    op.drop_table("mobile_push_devices")
