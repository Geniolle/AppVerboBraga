"""Livraria: a entrega a Tesouraria, no fecho da caixa, e a confirmacao de quem a recebeu.

Idempotente. As retiradas ja feitas ficam por confirmar. As devolucoes passam a ter o numero de documento da venda
(VS00000001) em vez de "Venda 1".
Regras: docs/specs/livraria-pos-v1.md.

Revision ID: livraria05
Revises: livraria04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "livraria05"
down_revision = "livraria04"
branch_labels = None
depends_on = None

MOVEMENTS = "bookstore_cash_movements"
KIND = "ck_bookstore_cash_movements_kind"
RECEIVED = "ck_bookstore_cash_movements_received"
COLUMNS = {
    "received_amount": "NUMERIC(10, 2)",
    "received_notes": "TEXT",
    "received_at": "TIMESTAMP WITH TIME ZONE",
    "received_by_user_id": "INTEGER",
    "received_by_name": "VARCHAR(150)",
}


def _drop_check(name: str) -> None:
    op.execute(sa.text(f"ALTER TABLE {MOVEMENTS} DROP CONSTRAINT IF EXISTS {name}"))


def upgrade() -> None:
    for name, kind in COLUMNS.items():
        op.execute(sa.text(f"ALTER TABLE {MOVEMENTS} ADD COLUMN IF NOT EXISTS {name} {kind}"))
    _drop_check(KIND)
    op.create_check_constraint(
        KIND, MOVEMENTS, "kind IN ('reinforcement', 'handover', 'closing_handover', 'refund')")
    _drop_check(RECEIVED)
    op.create_check_constraint(
        RECEIVED, MOVEMENTS,
        "(received_at IS NULL AND received_amount IS NULL AND received_by_user_id IS NULL AND received_by_name IS NULL) "
        "OR (kind IN ('handover', 'closing_handover') AND received_at IS NOT NULL AND received_amount IS NOT NULL "
        "AND received_amount >= 0 AND received_by_user_id IS NOT NULL AND received_by_name IS NOT NULL "
        "AND received_by_user_id <> created_by_user_id "
        "AND (received_amount = amount OR received_notes IS NOT NULL))",
    )

    op.execute(sa.text(
        f"UPDATE {MOVEMENTS} AS movement SET notes = 'VS' || lpad(sale.number::text, 8, '0') "
        "|| substr(movement.notes, length('Venda ' || sale.number) + 1) "
        "FROM bookstore_sales AS sale WHERE sale.id = movement.sale_id AND sale.entity_id = movement.entity_id "
        "AND movement.kind = 'refund' AND starts_with(movement.notes, 'Venda ' || sale.number || ':')"
    ))


def downgrade() -> None:
    _drop_check(RECEIVED)
    # Sem este tipo nao ha onde guardar a entrega do fecho.
    op.execute(sa.text(f"DELETE FROM {MOVEMENTS} WHERE kind = 'closing_handover'"))
    _drop_check(KIND)
    op.create_check_constraint(KIND, MOVEMENTS, "kind IN ('reinforcement', 'handover', 'refund')")
    for name in reversed(COLUMNS):
        op.drop_column(MOVEMENTS, name)
