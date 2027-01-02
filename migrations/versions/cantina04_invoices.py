"""Cantina: faturas enviadas para ler, as suas paginas e o nome que cada fornecedor da aos artigos.

Idempotente e aditiva: nenhuma tabela existente muda. Regras: docs/specs/cantina-pos-v1.md.

Revision ID: cantina04
Revises: mercadorias01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "cantina04"
down_revision = "mercadorias01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text(
        "CREATE TABLE IF NOT EXISTS canteen_invoices ("
        "id SERIAL PRIMARY KEY, "
        "entity_id INTEGER NOT NULL REFERENCES entities (id), "
        "number INTEGER NOT NULL, "
        "status VARCHAR(20) NOT NULL, "
        "attempt INTEGER NOT NULL DEFAULT 1, "
        "read_started_at TIMESTAMP WITH TIME ZONE NOT NULL, "
        "error TEXT, "
        "supplier_key VARCHAR(160), "
        "draft JSON, "
        "purchase_id INTEGER, "
        "created_by_user_id INTEGER NOT NULL, "
        "created_by_name VARCHAR(150) NOT NULL, "
        "created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), "
        "updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), "
        "CONSTRAINT uq_canteen_invoices_entity_id UNIQUE (entity_id, id), "
        "CONSTRAINT uq_canteen_invoices_number UNIQUE (entity_id, number), "
        "CONSTRAINT uq_canteen_invoices_purchase UNIQUE (entity_id, purchase_id), "
        "CONSTRAINT fk_canteen_invoices_purchase FOREIGN KEY (entity_id, purchase_id) "
        "REFERENCES canteen_purchases (entity_id, id), "
        "CONSTRAINT ck_canteen_invoices_status CHECK (status IN ('reading', 'failed', 'pending', 'done')), "
        "CONSTRAINT ck_canteen_invoices_done CHECK ((status = 'done') = (purchase_id IS NOT NULL)))"))
    op.execute(sa.text(
        "CREATE TABLE IF NOT EXISTS canteen_invoice_files ("
        "id SERIAL PRIMARY KEY, "
        "entity_id INTEGER NOT NULL REFERENCES entities (id), "
        "invoice_id INTEGER NOT NULL, "
        "position INTEGER NOT NULL, "
        "media_type VARCHAR(40) NOT NULL, "
        "content BYTEA NOT NULL, "
        "CONSTRAINT uq_canteen_invoice_files_position UNIQUE (invoice_id, position), "
        "CONSTRAINT fk_canteen_invoice_files_invoice FOREIGN KEY (entity_id, invoice_id) "
        "REFERENCES canteen_invoices (entity_id, id) ON DELETE CASCADE)"))
    op.execute(sa.text(
        "CREATE TABLE IF NOT EXISTS canteen_invoice_aliases ("
        "id SERIAL PRIMARY KEY, "
        "entity_id INTEGER NOT NULL REFERENCES entities (id), "
        "supplier_key VARCHAR(160) NOT NULL, "
        "line_key VARCHAR(200) NOT NULL, "
        "product_id INTEGER NOT NULL, "
        "units_per_package INTEGER NOT NULL, "
        "CONSTRAINT uq_canteen_invoice_aliases_line UNIQUE (entity_id, supplier_key, line_key), "
        "CONSTRAINT fk_canteen_invoice_aliases_product FOREIGN KEY (entity_id, product_id) "
        "REFERENCES canteen_products (entity_id, id) ON DELETE CASCADE, "
        "CONSTRAINT ck_canteen_invoice_aliases_units CHECK (units_per_package > 0))"))


def downgrade() -> None:
    for table in ("canteen_invoice_aliases", "canteen_invoice_files", "canteen_invoices"):
        op.execute(sa.text(f"DROP TABLE IF EXISTS {table}"))
