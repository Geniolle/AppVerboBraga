"""Suporte: ligacoes de acesso concedidas pela entidade legado ao Owner (aditiva e idempotente).

Revision ID: mtfase0_10
Revises: mtfase0_09
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "mtfase0_10"
down_revision = "mtfase0_09"
branch_labels = None
depends_on = None


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _has_table("support_entity_links"):
        op.create_table(
            "support_entity_links",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
            sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), nullable=False),
            sa.Column("granted_by_user_id", sa.Integer(), nullable=True),
            sa.Column("granted_by_name", sa.String(255), nullable=False, server_default=sa.text("''")),
            sa.Column("days", sa.Integer(), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("close_reason", sa.String(20), nullable=False, server_default=sa.text("''")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_support_entity_links_entity", "support_entity_links", ["entity_id"])
    if not _has_table("support_entity_link_events"):
        op.create_table(
            "support_entity_link_events",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
            sa.Column("link_id", sa.Integer(), sa.ForeignKey("support_entity_links.id", ondelete="CASCADE"), nullable=False),
            sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), nullable=False),
            sa.Column("actor_user_id", sa.Integer(), nullable=True),
            sa.Column("actor_name", sa.String(255), nullable=False, server_default=sa.text("''")),
            sa.Column("action", sa.String(40), nullable=False),
            sa.Column("detail", sa.Text(), nullable=False, server_default=sa.text("''")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_support_entity_link_events_link", "support_entity_link_events", ["link_id"])


def downgrade() -> None:
    op.drop_table("support_entity_link_events")
    op.drop_table("support_entity_links")
