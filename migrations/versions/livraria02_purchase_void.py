"""Livraria: anular uma compra, com autor e motivo, e o movimento que a retira do stock.

Idempotente. As compras e os movimentos existentes nao mudam.
Regras: docs/specs/livraria-pos-v1.md.

Revision ID: livraria02
Revises: livraria01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "livraria02"
down_revision = "livraria01"
branch_labels = None
depends_on = None

VOIDED = "ck_bookstore_purchases_voided"
MOVEMENTS = "bookstore_stock_movements"


def _movement_checks(purchase_kinds: str) -> dict[str, str]:
    exits = "'purchase_void', 'sale', 'loss', 'gift'" if "purchase_void" in purchase_kinds else "'sale', 'loss', 'gift'"
    return {
        "ck_bookstore_stock_movements_kind": (
            f"kind IN ({purchase_kinds}, 'sale', 'void', 'adjustment', 'loss', 'gift')"
        ),
        "ck_bookstore_stock_movements_quantity": (
            "quantity <> 0 AND (kind NOT IN ('purchase', 'void') OR quantity > 0) "
            f"AND (kind NOT IN ({exits}) OR quantity < 0)"
        ),
        "ck_bookstore_stock_movements_origin": (
            f"(kind IN ({purchase_kinds})) = (purchase_line_id IS NOT NULL) "
            "AND (kind IN ('sale', 'void')) = (sale_line_id IS NOT NULL)"
        ),
    }


def _replace_movement_checks(purchase_kinds: str) -> None:
    for name, condition in _movement_checks(purchase_kinds).items():
        op.execute(sa.text(f"ALTER TABLE {MOVEMENTS} DROP CONSTRAINT IF EXISTS {name}"))
        op.create_check_constraint(name, MOVEMENTS, condition)


def upgrade() -> None:
    for column, kind in (
        ("voided_at", "TIMESTAMP WITH TIME ZONE"),
        ("voided_by_user_id", "INTEGER"),
        ("voided_by_name", "VARCHAR(150)"),
        ("void_reason", "TEXT"),
    ):
        op.execute(sa.text(f"ALTER TABLE bookstore_purchases ADD COLUMN IF NOT EXISTS {column} {kind}"))
    op.execute(sa.text(f"ALTER TABLE bookstore_purchases DROP CONSTRAINT IF EXISTS {VOIDED}"))
    op.create_check_constraint(
        VOIDED,
        "bookstore_purchases",
        "voided_at IS NULL OR (voided_by_user_id IS NOT NULL AND voided_by_name IS NOT NULL AND void_reason IS NOT NULL)",
    )
    _replace_movement_checks("'purchase', 'purchase_void'")


def downgrade() -> None:
    # Falha se ja houver compras anuladas: voltar atras perderia o registo delas.
    _replace_movement_checks("'purchase'")
    op.drop_constraint(VOIDED, "bookstore_purchases", type_="check")
    for column in ("void_reason", "voided_by_name", "voided_by_user_id", "voided_at"):
        op.drop_column("bookstore_purchases", column)
