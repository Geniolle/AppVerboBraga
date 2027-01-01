"""Tabelas do modulo Mercadorias: listas, produtos, documentos e movimentos de stock.

Aditiva e idempotente: so cria tabelas novas, nenhuma tabela existente muda. A linha em app_modules cria-a
scripts/modules/setup_supplies.py, quando o modulo estiver pronto a ativar.
Modelo e regras: docs/specs/mercadorias-v1.md.

Revision ID: mercadorias01
Revises: cantina03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "mercadorias01"
down_revision = "cantina03"
branch_labels = None
depends_on = None

# Da ultima a criar para a primeira: cada tabela so depende das que ficam depois dela.
TABLES = (
    "supplies_movements",
    "supplies_products",
    "supplies_documents",
    "supplies_settings",
    "supplies_lists",
)


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _has_table("supplies_lists"):
        op.create_table(
            "supplies_lists",
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('entity_id', sa.Integer(), nullable=False),
            sa.Column('kind', sa.String(length=20), nullable=False),
            sa.Column('name', sa.String(length=160), nullable=False),
            sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.CheckConstraint("kind IN ('category', 'exit_reason')", name='ck_supplies_lists_kind'),
            sa.ForeignKeyConstraint(['entity_id'], ['entities.id']),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('entity_id', 'id', name='uq_supplies_lists_entity_id'),
            sa.UniqueConstraint('entity_id', 'kind', 'name', name='uq_supplies_lists_name'),
        )

    if not _has_table("supplies_settings"):
        op.create_table(
            "supplies_settings",
            sa.Column('entity_id', sa.Integer(), autoincrement=False, nullable=False),
            sa.Column('expiry_warning_days', sa.Integer(), server_default=sa.text('30'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.CheckConstraint('expiry_warning_days >= 0', name='ck_supplies_settings_expiry'),
            sa.ForeignKeyConstraint(['entity_id'], ['entities.id']),
            sa.PrimaryKeyConstraint('entity_id'),
        )

    if not _has_table("supplies_documents"):
        op.create_table(
            "supplies_documents",
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('entity_id', sa.Integer(), nullable=False),
            sa.Column('number', sa.Integer(), nullable=False),
            sa.Column('kind', sa.String(length=20), nullable=False),
            sa.Column('occurred_on', sa.Date(), nullable=False),
            sa.Column('request_key', sa.String(length=64), nullable=False),
            sa.Column('origin', sa.String(length=20), nullable=True),
            sa.Column('supplier_name', sa.String(length=160), nullable=True),
            sa.Column('total', sa.Numeric(precision=10, scale=2), nullable=True),
            sa.Column('reason_id', sa.Integer(), nullable=True),
            sa.Column('department_id', sa.Integer(), nullable=True),
            sa.Column('notes', sa.Text(), nullable=True),
            sa.Column('created_by_user_id', sa.Integer(), nullable=False),
            sa.Column('created_by_name', sa.String(length=150), nullable=False),
            sa.Column('voided_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('voided_by_user_id', sa.Integer(), nullable=True),
            sa.Column('voided_by_name', sa.String(length=150), nullable=True),
            sa.Column('void_reason', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.CheckConstraint("(kind = 'entry') = (origin IS NOT NULL) AND (origin IS NULL OR origin IN ('purchase', 'donation'))", name='ck_supplies_documents_origin'),
            sa.CheckConstraint("(kind = 'exit') = (reason_id IS NOT NULL) AND (kind = 'exit') = (department_id IS NOT NULL)", name='ck_supplies_documents_exit'),
            sa.CheckConstraint("(total IS NULL OR (total >= 0 AND origin IS NOT NULL AND origin = 'purchase')) AND (supplier_name IS NULL OR kind = 'entry')", name='ck_supplies_documents_purchase'),
            sa.CheckConstraint("kind <> 'count' OR notes IS NOT NULL", name='ck_supplies_documents_count'),
            sa.CheckConstraint("kind IN ('entry', 'exit', 'count')", name='ck_supplies_documents_kind'),
            sa.CheckConstraint('voided_at IS NULL OR (voided_by_user_id IS NOT NULL AND voided_by_name IS NOT NULL AND void_reason IS NOT NULL)', name='ck_supplies_documents_voided'),
            sa.ForeignKeyConstraint(['entity_id', 'department_id'], ['departments.entity_id', 'departments.id'], name='fk_supplies_documents_department'),
            sa.ForeignKeyConstraint(['entity_id', 'reason_id'], ['supplies_lists.entity_id', 'supplies_lists.id'], name='fk_supplies_documents_reason'),
            sa.ForeignKeyConstraint(['entity_id'], ['entities.id']),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('entity_id', 'id', name='uq_supplies_documents_entity_id'),
            sa.UniqueConstraint('entity_id', 'number', name='uq_supplies_documents_number'),
            sa.UniqueConstraint('entity_id', 'request_key', name='uq_supplies_documents_request_key'),
        )
        op.create_index('ix_supplies_documents_department', 'supplies_documents', ['entity_id', 'department_id'], unique=False)
        op.create_index('ix_supplies_documents_entity_date', 'supplies_documents', ['entity_id', 'occurred_on'], unique=False)

    if not _has_table("supplies_products"):
        op.create_table(
            "supplies_products",
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('entity_id', sa.Integer(), nullable=False),
            sa.Column('number', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=160), nullable=False),
            sa.Column('name_key', sa.String(length=255), nullable=False),
            sa.Column('category_id', sa.Integer(), nullable=False),
            sa.Column('image_path', sa.String(length=255), nullable=True),
            sa.Column('min_stock', sa.Integer(), server_default=sa.text('0'), nullable=False),
            sa.Column('stock_quantity', sa.Integer(), server_default=sa.text('0'), nullable=False),
            sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.CheckConstraint("name_key <> ''", name='ck_supplies_products_name_key'),
            sa.CheckConstraint('is_active OR stock_quantity = 0', name='ck_supplies_products_inactive'),
            sa.CheckConstraint('min_stock >= 0 AND stock_quantity >= 0', name='ck_supplies_products_stock'),
            sa.ForeignKeyConstraint(['entity_id', 'category_id'], ['supplies_lists.entity_id', 'supplies_lists.id'], name='fk_supplies_products_category'),
            sa.ForeignKeyConstraint(['entity_id'], ['entities.id']),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('entity_id', 'id', name='uq_supplies_products_entity_id'),
            sa.UniqueConstraint('entity_id', 'name_key', name='uq_supplies_products_name_key'),
            sa.UniqueConstraint('entity_id', 'number', name='uq_supplies_products_number'),
        )

    if not _has_table("supplies_movements"):
        op.create_table(
            "supplies_movements",
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('entity_id', sa.Integer(), nullable=False),
            sa.Column('document_id', sa.Integer(), nullable=False),
            sa.Column('line_number', sa.Integer(), nullable=False),
            sa.Column('product_id', sa.Integer(), nullable=False),
            sa.Column('kind', sa.String(length=20), nullable=False),
            sa.Column('quantity', sa.Integer(), nullable=False),
            sa.Column('expires_on', sa.Date(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.CheckConstraint("expires_on IS NULL OR kind = 'entry'", name='ck_supplies_movements_expiry'),
            sa.CheckConstraint("kind IN ('entry', 'exit', 'count', 'void')", name='ck_supplies_movements_kind'),
            sa.CheckConstraint("quantity <> 0 AND (kind <> 'entry' OR quantity > 0) AND (kind <> 'exit' OR quantity < 0)", name='ck_supplies_movements_quantity'),
            sa.ForeignKeyConstraint(['entity_id', 'document_id'], ['supplies_documents.entity_id', 'supplies_documents.id'], name='fk_supplies_movements_document'),
            sa.ForeignKeyConstraint(['entity_id', 'product_id'], ['supplies_products.entity_id', 'supplies_products.id'], name='fk_supplies_movements_product'),
            sa.ForeignKeyConstraint(['entity_id'], ['entities.id']),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('document_id', 'line_number', 'kind', name='uq_supplies_movements_line'),
        )
        op.create_index('ix_supplies_movements_product', 'supplies_movements', ['entity_id', 'product_id', 'created_at'], unique=False)


def downgrade() -> None:
    for table_name in TABLES:
        op.drop_table(table_name)
