"""Suporte: solicitacoes e mensagens por entidade (aditiva e idempotente).

Revision ID: mtfase0_06
Revises: mtfase0_05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "mtfase0_06"
down_revision = "mtfase0_05"
branch_labels = None
depends_on = None


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return sa.inspect(op.get_bind()).has_table(table_name)


def upgrade() -> None:
    if not _has_table("support_tickets"):
        op.create_table(
            "support_tickets",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), nullable=False),
            sa.Column("subject", sa.String(200), nullable=False),
            sa.Column("category", sa.String(40), nullable=False),
            sa.Column("related_menu_key", sa.String(80), nullable=False, server_default=sa.text("''")),
            sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'aberto'")),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.Column("created_by_name", sa.String(255), nullable=False, server_default=sa.text("''")),
            sa.Column("created_by_email", sa.String(255), nullable=False, server_default=sa.text("''")),
            sa.Column("owner_unread", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("entity_unread", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
            sa.UniqueConstraint("entity_id", "id", name="uq_support_tickets_entity_id"),
        )
        op.create_index("ix_support_tickets_entity", "support_tickets", ["entity_id"])
    if not _has_table("support_messages"):
        op.create_table(
            "support_messages",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), nullable=False),
            sa.Column("ticket_id", sa.BigInteger(), nullable=False),
            sa.Column("author_user_id", sa.Integer(), nullable=True),
            sa.Column("author_name", sa.String(255), nullable=False, server_default=sa.text("''")),
            sa.Column("author_is_owner", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
            sa.ForeignKeyConstraint(
                ["entity_id", "ticket_id"],
                ["support_tickets.entity_id", "support_tickets.id"],
                name="fk_support_messages_ticket",
                ondelete="CASCADE",
            ),
        )
        op.create_index("ix_support_messages_ticket", "support_messages", ["entity_id", "ticket_id"])


def downgrade() -> None:
    op.drop_table("support_messages")
    op.drop_table("support_tickets")
