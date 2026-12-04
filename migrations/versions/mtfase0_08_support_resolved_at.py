"""Suporte: data de resolucao para prazo de confirmacao (aditiva e idempotente).

Revision ID: mtfase0_08
Revises: mtfase0_07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "mtfase0_08"
down_revision = "mtfase0_07"
branch_labels = None
depends_on = None


def _has_column(table_name: str, column_name: str) -> bool:
    if context.is_offline_mode():
        return False
    columns = sa.inspect(op.get_bind()).get_columns(table_name)
    return any(column["name"] == column_name for column in columns)


def upgrade() -> None:
    if not _has_column("support_tickets", "resolved_at"):
        op.add_column("support_tickets", sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True))
        op.execute(
            "UPDATE support_tickets SET resolved_at = updated_at "
            "WHERE status = 'resolvido' AND resolved_at IS NULL"
        )


def downgrade() -> None:
    op.drop_column("support_tickets", "resolved_at")
