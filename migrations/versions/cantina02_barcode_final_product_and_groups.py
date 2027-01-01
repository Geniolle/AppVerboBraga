"""Cantina: codigo de barras obrigatorio, materia-prima e grupos de artigos.

Um artigo tem sempre codigo de barras. Um menu pode nao ter, porque nao tem stock.
is_final: falso numa materia-prima, que se compra e se conta mas nao se vende. Os artigos existentes ficam todos finais.
group_id: os artigos do mesmo grupo ficam num so cartao no ponto de venda. Nenhum artigo fica num grupo.

Idempotente. Para com um erro claro se ainda houver artigos sem codigo: primeiro corrigem-se os dados.
Regras: docs/specs/cantina-pos-v1.md.

Revision ID: cantina02
Revises: livraria10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "cantina02"
down_revision = "livraria10"
branch_labels = None
depends_on = None

TABLE = "canteen_products"
REQUIRED = "ck_canteen_products_barcode_required"
RULE = "is_pack OR barcode IS NOT NULL"
LISTS, KIND = "canteen_lists", "ck_canteen_lists_kind"
KINDS = "'category', 'brand', 'supplier', 'gift_reason'"
GROUP_LINK = "fk_canteen_products_group"


def _replace_kinds(kinds: str) -> None:
    op.execute(sa.text(f"ALTER TABLE {LISTS} DROP CONSTRAINT IF EXISTS {KIND}"))
    op.create_check_constraint(KIND, LISTS, f"kind IN ({kinds})")


def upgrade() -> None:
    missing = op.get_bind().scalar(sa.text(f"SELECT count(*) FROM {TABLE} WHERE NOT ({RULE})"))
    if missing:
        raise RuntimeError(f"Ha {missing} artigos da Cantina sem codigo de barras. Corrija-os antes desta migration.")
    op.execute(sa.text(f"ALTER TABLE {TABLE} DROP CONSTRAINT IF EXISTS {REQUIRED}"))
    op.create_check_constraint(REQUIRED, TABLE, RULE)
    op.execute(sa.text(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS is_final BOOLEAN NOT NULL DEFAULT true"))
    _replace_kinds(f"{KINDS}, 'group'")
    op.execute(sa.text(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS group_id INTEGER"))
    op.execute(sa.text(f"ALTER TABLE {TABLE} DROP CONSTRAINT IF EXISTS {GROUP_LINK}"))
    op.create_foreign_key(GROUP_LINK, TABLE, LISTS, ["entity_id", "group_id"], ["entity_id", "id"])


def downgrade() -> None:
    op.drop_constraint(GROUP_LINK, TABLE, type_="foreignkey")
    op.drop_column(TABLE, "group_id")
    op.execute(sa.text(f"DELETE FROM {LISTS} WHERE kind = 'group'"))
    _replace_kinds(KINDS)
    op.drop_column(TABLE, "is_final")
    op.drop_constraint(REQUIRED, TABLE, type_="check")
