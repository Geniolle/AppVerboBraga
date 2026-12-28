"""Livraria: fornecedores com o site onde se procuram o ISBN e a capa.

Idempotente. Os fornecedores ficam em bookstore_lists; as compras continuam a guardar o nome em texto.
Regras: docs/specs/livraria-pos-v1.md.

Revision ID: livraria06
Revises: livraria05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "livraria06"
down_revision = "livraria05"
branch_labels = None
depends_on = None

LISTS = "bookstore_lists"
KIND = "ck_bookstore_lists_kind"
WEBSITE = "ck_bookstore_lists_website"


def _drop_check(name: str) -> None:
    op.execute(sa.text(f"ALTER TABLE {LISTS} DROP CONSTRAINT IF EXISTS {name}"))


def upgrade() -> None:
    op.execute(sa.text(f"ALTER TABLE {LISTS} ADD COLUMN IF NOT EXISTS website VARCHAR(255)"))
    _drop_check(KIND)
    op.create_check_constraint(KIND, LISTS, "kind IN ('category', 'author', 'publisher', 'supplier')")
    _drop_check(WEBSITE)
    op.create_check_constraint(WEBSITE, LISTS, "website IS NULL OR kind = 'supplier'")


def downgrade() -> None:
    op.execute(sa.text(f"DELETE FROM {LISTS} WHERE kind = 'supplier'"))
    _drop_check(WEBSITE)
    _drop_check(KIND)
    op.create_check_constraint(KIND, LISTS, "kind IN ('category', 'author', 'publisher')")
    op.execute(sa.text(f"ALTER TABLE {LISTS} DROP COLUMN IF EXISTS website"))
