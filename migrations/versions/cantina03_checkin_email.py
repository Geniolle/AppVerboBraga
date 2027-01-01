"""Cantina: check-in de quem compra, entidades que compram nela e comprovativo por email.

Idempotente e aditiva: os check-ins que ja existem ficam da Livraria. Regras: docs/specs/cantina-pos-v1.md.

Revision ID: cantina03
Revises: cantina02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "cantina03"
down_revision = "cantina02"
branch_labels = None
depends_on = None


def _constraint(table: str, name: str, rule: str) -> None:
    op.execute(sa.text(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}"))
    op.execute(sa.text(f"ALTER TABLE {table} ADD CONSTRAINT {name} {rule}"))


def upgrade() -> None:
    op.execute(sa.text(
        "ALTER TABLE bookstore_checkins ADD COLUMN IF NOT EXISTS shop VARCHAR(20) NOT NULL DEFAULT 'livraria'"))
    _constraint("bookstore_checkins", "ck_bookstore_checkins_shop", "CHECK (shop IN ('livraria', 'cantina'))")
    op.execute(sa.text(
        "ALTER TABLE canteen_settings ADD COLUMN IF NOT EXISTS checkin_enabled BOOLEAN NOT NULL DEFAULT true"))
    op.execute(sa.text(
        "ALTER TABLE canteen_settings ADD COLUMN IF NOT EXISTS receipt_printing BOOLEAN NOT NULL DEFAULT false"))
    op.execute(sa.text("ALTER TABLE canteen_sales ADD COLUMN IF NOT EXISTS checkin_id INTEGER"))
    _constraint("canteen_sales", "uq_canteen_sales_checkin", "UNIQUE (entity_id, checkin_id)")
    _constraint("canteen_sales", "fk_canteen_sales_checkin",
                "FOREIGN KEY (entity_id, checkin_id) REFERENCES bookstore_checkins (entity_id, id)")
    op.execute(sa.text(
        "CREATE TABLE IF NOT EXISTS canteen_buyer_entities ("
        "store_entity_id INTEGER NOT NULL REFERENCES entities (id), "
        "buyer_entity_id INTEGER NOT NULL REFERENCES entities (id), "
        "PRIMARY KEY (store_entity_id, buyer_entity_id), "
        "CONSTRAINT ck_canteen_buyer_entities_other CHECK (store_entity_id <> buyer_entity_id))"))


def downgrade() -> None:
    op.execute(sa.text("DROP TABLE IF EXISTS canteen_buyer_entities"))
    op.execute(sa.text("ALTER TABLE canteen_sales DROP COLUMN IF EXISTS checkin_id"))
    op.execute(sa.text("ALTER TABLE canteen_settings DROP COLUMN IF EXISTS receipt_printing"))
    op.execute(sa.text("ALTER TABLE canteen_settings DROP COLUMN IF EXISTS checkin_enabled"))
    # Sem a coluna, um check-in da Cantina passava a ser da Livraria.
    op.execute(sa.text("DELETE FROM bookstore_checkins WHERE shop = 'cantina'"))
    op.execute(sa.text("ALTER TABLE bookstore_checkins DROP COLUMN IF EXISTS shop"))
