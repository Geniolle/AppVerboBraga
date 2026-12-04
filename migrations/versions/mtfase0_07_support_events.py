"""Suporte: log de atividades do pedido (aditiva e idempotente).

Revision ID: mtfase0_07
Revises: mtfase0_06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "mtfase0_07"
down_revision = "mtfase0_06"
branch_labels = None
depends_on = None


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return sa.inspect(op.get_bind()).has_table(table_name)


def upgrade() -> None:
    if not _has_table("support_events"):
        op.create_table(
            "support_events",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), nullable=False),
            sa.Column("ticket_id", sa.BigInteger(), nullable=False),
            sa.Column("actor_user_id", sa.Integer(), nullable=True),
            sa.Column("actor_name", sa.String(255), nullable=False, server_default=sa.text("''")),
            sa.Column("action", sa.String(40), nullable=False),
            sa.Column("detail", sa.Text(), nullable=False, server_default=sa.text("''")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
            sa.ForeignKeyConstraint(
                ["entity_id", "ticket_id"],
                ["support_tickets.entity_id", "support_tickets.id"],
                name="fk_support_events_ticket",
                ondelete="CASCADE",
            ),
        )
        op.create_index("ix_support_events_ticket", "support_events", ["entity_id", "ticket_id"])


def downgrade() -> None:
    op.drop_table("support_events")
