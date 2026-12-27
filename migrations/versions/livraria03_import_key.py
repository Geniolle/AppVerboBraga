"""Livraria: linha da folha AppVerboShop de onde veio cada linha de compra, para nao entrar duas vezes.

Idempotente. As linhas de compra existentes ficam sem valor.
Regras: docs/specs/livraria-pos-v1.md.

Revision ID: livraria03
Revises: livraria02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "livraria03"
down_revision = "livraria02"
branch_labels = None
depends_on = None

TABLE, UNIQUE = "bookstore_purchase_lines", "uq_bookstore_purchase_lines_import_key"


def upgrade() -> None:
    op.execute(sa.text(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS import_key VARCHAR(40)"))
    op.execute(sa.text(f"ALTER TABLE {TABLE} DROP CONSTRAINT IF EXISTS {UNIQUE}"))
    op.create_unique_constraint(UNIQUE, TABLE, ["entity_id", "import_key"])


def downgrade() -> None:
    op.drop_constraint(UNIQUE, TABLE, type_="unique")
    op.drop_column(TABLE, "import_key")
