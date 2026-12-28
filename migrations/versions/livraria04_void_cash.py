"""Livraria: a caixa onde uma venda foi anulada.

As contas de uma caixa fechada nao mudam quando a venda se anula noutro dia: a devolucao conta na caixa aberta
nesse momento. Idempotente. Nenhuma venda existente muda.
Regras: docs/specs/livraria-pos-v1.md.

Revision ID: livraria04
Revises: livraria03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "livraria04"
down_revision = "livraria03"
branch_labels = None
depends_on = None

SALES = "bookstore_sales"
COLUMN = "voided_cash_session_id"
LINK = "fk_bookstore_sales_voided_cash_session"
VOIDED = "ck_bookstore_sales_voided"
REQUIRED = "voided_at IS NOT NULL AND voided_by_user_id IS NOT NULL AND void_reason IS NOT NULL"


def _replace_check(required: str) -> None:
    op.execute(sa.text(f"ALTER TABLE {SALES} DROP CONSTRAINT IF EXISTS {VOIDED}"))
    op.create_check_constraint(VOIDED, SALES, f"status <> 'voided' OR ({required})")


def upgrade() -> None:
    op.execute(sa.text(f"ALTER TABLE {SALES} ADD COLUMN IF NOT EXISTS {COLUMN} INTEGER"))
    op.execute(sa.text(f"ALTER TABLE {SALES} DROP CONSTRAINT IF EXISTS {LINK}"))
    op.create_foreign_key(LINK, SALES, "bookstore_cash_sessions", ["entity_id", COLUMN], ["entity_id", "id"])
    _replace_check(f"{REQUIRED} AND {COLUMN} IS NOT NULL")
    op.execute(sa.text(
        f"CREATE INDEX IF NOT EXISTS ix_bookstore_sales_voided_cash_session ON {SALES} (entity_id, {COLUMN})"
    ))


def downgrade() -> None:
    op.drop_index("ix_bookstore_sales_voided_cash_session", table_name=SALES)
    _replace_check(REQUIRED)
    op.drop_constraint(LINK, SALES, type_="foreignkey")
    op.drop_column(SALES, COLUMN)
