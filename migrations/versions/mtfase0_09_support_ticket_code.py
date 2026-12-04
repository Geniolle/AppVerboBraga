"""Suporte: codigo sequencial global por solicitacao (G00 + ano 2 digitos + sequencial 5 digitos).

Aditiva e idempotente. Preenche codigos das solicitacoes existentes em ordem de criacao.

Revision ID: mtfase0_09
Revises: mtfase0_08
"""

from __future__ import annotations

from datetime import timezone

import sqlalchemy as sa
from alembic import context, op

revision = "mtfase0_09"
down_revision = "mtfase0_08"
branch_labels = None
depends_on = None

COUNTER_KEY = "tickets"


def _has_column(table_name: str, column_name: str) -> bool:
    if context.is_offline_mode():
        return False
    columns = sa.inspect(op.get_bind()).get_columns(table_name)
    return any(column["name"] == column_name for column in columns)


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _has_table("support_ticket_counters"):
        op.create_table(
            "support_ticket_counters",
            sa.Column("key", sa.String(20), primary_key=True),
            sa.Column("last_value", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        )
    if _has_column("support_tickets", "code"):
        return

    op.add_column("support_tickets", sa.Column("code", sa.String(10), nullable=False, server_default=sa.text("''")))
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, created_at FROM support_tickets ORDER BY created_at, id")).fetchall()
    sequence = 0
    for row in rows:
        sequence += 1
        year = row.created_at.astimezone(timezone.utc).year
        bind.execute(
            sa.text("UPDATE support_tickets SET code = :code WHERE id = :id"),
            {"code": f"G00{year % 100:02d}{sequence:05d}", "id": row.id},
        )
    op.create_unique_constraint("uq_support_tickets_code", "support_tickets", ["code"])
    bind.execute(sa.text("DELETE FROM support_ticket_counters WHERE key = :key"), {"key": COUNTER_KEY})
    bind.execute(
        sa.text("INSERT INTO support_ticket_counters (key, last_value) VALUES (:key, :value)"),
        {"key": COUNTER_KEY, "value": sequence},
    )


def downgrade() -> None:
    op.drop_constraint("uq_support_tickets_code", "support_tickets", type_="unique")
    op.drop_column("support_tickets", "code")
    op.drop_table("support_ticket_counters")
