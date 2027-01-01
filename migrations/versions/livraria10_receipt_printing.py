"""Livraria: se a loja tem impressora de comprovativos. Sem ela, o comprovativo vai por email.

Idempotente. Regras: docs/specs/livraria-pos-v1.md.

Revision ID: livraria10
Revises: cantina01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "livraria10"
down_revision = "cantina01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text(
        "ALTER TABLE bookstore_settings ADD COLUMN IF NOT EXISTS receipt_printing BOOLEAN NOT NULL DEFAULT false"))


def downgrade() -> None:
    op.execute(sa.text("ALTER TABLE bookstore_settings DROP COLUMN IF EXISTS receipt_printing"))
