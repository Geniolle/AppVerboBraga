"""Tabelas do modulo Cantina: catalogo, menus combinados, compras, stock, vendas e caixa.

Aditiva e idempotente: so cria tabelas novas, nenhuma tabela existente muda.
Modelo e regras: docs/specs/cantina-pos-v1.md.

Revision ID: cantina01
Revises: supportlinkbig01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "cantina01"
down_revision = "supportlinkbig01"
branch_labels = None
depends_on = None

# Da ultima a criar para a primeira: cada tabela so depende das que ficam depois dela.
TABLES = (
    "canteen_stock_movements",
    "canteen_sale_payments",
    "canteen_sale_lines",
    "canteen_purchase_lines",
    "canteen_pack_items",
    "canteen_cash_movements",
    "canteen_sales",
    "canteen_products",
    "canteen_settings",
    "canteen_purchases",
    "canteen_payment_methods",
    "canteen_lists",
    "canteen_cash_sessions",
)


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _has_table("canteen_cash_sessions"):
        op.create_table(
            "canteen_cash_sessions",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(length=20), server_default=sa.text("'open'"), nullable=False),
            sa.Column("opening_amount", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("opened_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("opened_by_user_id", sa.Integer(), nullable=False),
            sa.Column("opened_by_name", sa.String(length=150), nullable=False),
            sa.Column("expected_amount", sa.Numeric(precision=10, scale=2), nullable=True),
            sa.Column("counted_amount", sa.Numeric(precision=10, scale=2), nullable=True),
            sa.Column("count_details", sa.JSON(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("closed_by_user_id", sa.Integer(), nullable=True),
            sa.Column("closed_by_name", sa.String(length=150), nullable=True),
            sa.CheckConstraint(
                "status = 'open' OR (closed_at IS NOT NULL AND expected_amount IS NOT NULL AND counted_amount IS NOT NULL)",
                name="ck_canteen_cash_sessions_closed",
            ),
            sa.CheckConstraint("status IN ('open', 'closed')", name="ck_canteen_cash_sessions_status"),
            sa.CheckConstraint("opening_amount >= 0", name="ck_canteen_cash_sessions_opening"),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_canteen_cash_sessions_entity_id"),
            sa.UniqueConstraint("entity_id", "number", name="uq_canteen_cash_sessions_number"),
        )
        op.create_index(
            "uq_canteen_cash_sessions_open",
            "canteen_cash_sessions",
            ["entity_id"],
            unique=True,
            postgresql_where=sa.text("status = 'open'"),
            sqlite_where=sa.text("status = 'open'"),
        )

    if not _has_table("canteen_lists"):
        op.create_table(
            "canteen_lists",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(length=20), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.CheckConstraint(
                "kind IN ('category', 'brand', 'supplier', 'gift_reason')", name="ck_canteen_lists_kind"
            ),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_canteen_lists_entity_id"),
            sa.UniqueConstraint("entity_id", "kind", "name", name="uq_canteen_lists_name"),
        )

    if not _has_table("canteen_payment_methods"):
        op.create_table(
            "canteen_payment_methods",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=80), nullable=False),
            sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("gives_change", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("is_credit", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("goes_to_drawer", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.CheckConstraint("NOT (is_credit AND goes_to_drawer)", name="ck_canteen_payment_methods_credit"),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_canteen_payment_methods_entity_id"),
            sa.UniqueConstraint("entity_id", "name", name="uq_canteen_payment_methods_name"),
        )

    if not _has_table("canteen_purchases"):
        op.create_table(
            "canteen_purchases",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("supplier_name", sa.String(length=160), nullable=False),
            sa.Column("purchased_on", sa.Date(), nullable=False),
            sa.Column("invoice_number", sa.String(length=80), nullable=True),
            sa.Column("is_donation", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=False),
            sa.Column("created_by_name", sa.String(length=150), nullable=False),
            sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("voided_by_user_id", sa.Integer(), nullable=True),
            sa.Column("voided_by_name", sa.String(length=150), nullable=True),
            sa.Column("void_reason", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.CheckConstraint(
                "voided_at IS NULL OR (voided_by_user_id IS NOT NULL AND voided_by_name IS NOT NULL AND void_reason IS NOT NULL)",
                name="ck_canteen_purchases_voided",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_canteen_purchases_entity_id"),
            sa.UniqueConstraint("entity_id", "number", name="uq_canteen_purchases_number"),
        )
        op.create_index(
            "ix_canteen_purchases_entity_date", "canteen_purchases", ["entity_id", "purchased_on"], unique=False
        )

    if not _has_table("canteen_settings"):
        op.create_table(
            "canteen_settings",
            sa.Column("entity_id", sa.Integer(), autoincrement=False, nullable=False),
            sa.Column(
                "discount_limit_percent", sa.Numeric(precision=5, scale=2), server_default=sa.text("10"), nullable=False
            ),
            sa.Column("allow_sale_without_stock", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("sellers_can_gift", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("target_margin_percent", sa.Numeric(precision=6, scale=2), nullable=True),
            sa.Column("store_name", sa.String(length=80), nullable=True),
            sa.Column("logo_path", sa.String(length=255), nullable=True),
            sa.Column("receipt_header", sa.Text(), nullable=True),
            sa.Column("receipt_footer", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.CheckConstraint(
                "discount_limit_percent >= 0 AND discount_limit_percent <= 100", name="ck_canteen_settings_discount"
            ),
            sa.CheckConstraint(
                "target_margin_percent IS NULL OR target_margin_percent >= 0", name="ck_canteen_settings_margin"
            ),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("entity_id"),
        )

    if not _has_table("canteen_products"):
        op.create_table(
            "canteen_products",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("category_id", sa.Integer(), nullable=True),
            sa.Column("brand_id", sa.Integer(), nullable=True),
            sa.Column("size", sa.String(length=40), nullable=True),
            sa.Column("barcode", sa.String(length=64), nullable=True),
            sa.Column("is_pack", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("price", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("image_path", sa.String(length=255), nullable=True),
            sa.Column("min_stock", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("stock_quantity", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("average_cost", sa.Numeric(precision=12, scale=4), nullable=True),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.CheckConstraint("barcode IS NULL OR barcode <> ''", name="ck_canteen_products_barcode"),
            sa.CheckConstraint(
                "NOT is_pack OR (stock_quantity = 0 AND average_cost IS NULL AND min_stock = 0)",
                name="ck_canteen_products_pack",
            ),
            sa.CheckConstraint(
                "price >= 0 AND min_stock >= 0 AND (average_cost IS NULL OR average_cost >= 0)",
                name="ck_canteen_products_values",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "brand_id"],
                ["canteen_lists.entity_id", "canteen_lists.id"],
                name="fk_canteen_products_brand",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "category_id"],
                ["canteen_lists.entity_id", "canteen_lists.id"],
                name="fk_canteen_products_category",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "barcode", name="uq_canteen_products_barcode"),
            sa.UniqueConstraint("entity_id", "id", name="uq_canteen_products_entity_id"),
            sa.UniqueConstraint("entity_id", "number", name="uq_canteen_products_number"),
        )
        op.create_index("ix_canteen_products_entity_title", "canteen_products", ["entity_id", "title"], unique=False)

    if not _has_table("canteen_sales"):
        op.create_table(
            "canteen_sales",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("client_request_id", sa.String(length=36), nullable=False),
            sa.Column("kind", sa.String(length=20), server_default=sa.text("'sale'"), nullable=False),
            sa.Column("gift_reason", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=20), server_default=sa.text("'completed'"), nullable=False),
            sa.Column("cash_session_id", sa.Integer(), nullable=False),
            sa.Column("sold_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("seller_user_id", sa.Integer(), nullable=False),
            sa.Column("seller_name", sa.String(length=150), nullable=False),
            sa.Column("customer_entity_id", sa.Integer(), nullable=True),
            sa.Column("customer_member_id", sa.BigInteger(), nullable=True),
            sa.Column("customer_name", sa.String(length=150), nullable=True),
            sa.Column("customer_phone", sa.String(length=40), nullable=True),
            sa.Column("subtotal", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("discount_total", sa.Numeric(precision=10, scale=2), server_default=sa.text("0"), nullable=False),
            sa.Column("total", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("voided_by_user_id", sa.Integer(), nullable=True),
            sa.Column("voided_by_name", sa.String(length=150), nullable=True),
            sa.Column("void_reason", sa.Text(), nullable=True),
            sa.Column("voided_cash_session_id", sa.Integer(), nullable=True),
            sa.CheckConstraint(
                "(kind = 'gift') = (gift_reason IS NOT NULL) AND (kind <> 'gift' OR total = 0)",
                name="ck_canteen_sales_gift",
            ),
            sa.CheckConstraint("kind IN ('sale', 'gift')", name="ck_canteen_sales_kind"),
            sa.CheckConstraint(
                "status <> 'voided' OR (voided_at IS NOT NULL AND voided_by_user_id IS NOT NULL AND void_reason IS NOT NULL AND voided_cash_session_id IS NOT NULL)",
                name="ck_canteen_sales_voided",
            ),
            sa.CheckConstraint("status IN ('completed', 'voided')", name="ck_canteen_sales_status"),
            sa.CheckConstraint(
                "(customer_entity_id IS NULL) = (customer_member_id IS NULL)", name="ck_canteen_sales_person"
            ),
            sa.CheckConstraint(
                "discount_total >= 0 AND total >= 0 AND total = subtotal - discount_total",
                name="ck_canteen_sales_totals",
            ),
            sa.ForeignKeyConstraint(
                ["customer_entity_id", "customer_member_id"],
                ["entity_members.entity_id", "entity_members.id"],
                name="fk_canteen_sales_customer",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "cash_session_id"],
                ["canteen_cash_sessions.entity_id", "canteen_cash_sessions.id"],
                name="fk_canteen_sales_cash_session",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "voided_cash_session_id"],
                ["canteen_cash_sessions.entity_id", "canteen_cash_sessions.id"],
                name="fk_canteen_sales_voided_cash_session",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "client_request_id", name="uq_canteen_sales_client_request"),
            sa.UniqueConstraint("entity_id", "id", name="uq_canteen_sales_entity_id"),
            sa.UniqueConstraint("entity_id", "number", name="uq_canteen_sales_number"),
        )
        op.create_index(
            "ix_canteen_sales_cash_session", "canteen_sales", ["entity_id", "cash_session_id"], unique=False
        )
        op.create_index("ix_canteen_sales_entity_date", "canteen_sales", ["entity_id", "sold_at"], unique=False)
        op.create_index(
            "ix_canteen_sales_voided_cash_session",
            "canteen_sales",
            ["entity_id", "voided_cash_session_id"],
            unique=False,
        )

    if not _has_table("canteen_cash_movements"):
        op.create_table(
            "canteen_cash_movements",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("cash_session_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(length=20), nullable=False),
            sa.Column("amount", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("sale_id", sa.Integer(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), nullable=False),
            sa.Column("created_by_name", sa.String(length=150), nullable=False),
            sa.Column("received_amount", sa.Numeric(precision=10, scale=2), nullable=True),
            sa.Column("received_notes", sa.Text(), nullable=True),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("received_by_user_id", sa.Integer(), nullable=True),
            sa.Column("received_by_name", sa.String(length=150), nullable=True),
            sa.CheckConstraint(
                "(received_at IS NULL AND received_amount IS NULL AND received_by_user_id IS NULL AND received_by_name IS NULL) OR (kind IN ('handover', 'closing_handover') AND received_at IS NOT NULL AND received_amount IS NOT NULL AND received_amount >= 0 AND received_by_user_id IS NOT NULL AND received_by_name IS NOT NULL AND received_by_user_id <> created_by_user_id AND (received_amount = amount OR received_notes IS NOT NULL))",
                name="ck_canteen_cash_movements_received",
            ),
            sa.CheckConstraint("kind <> 'refund' OR sale_id IS NOT NULL", name="ck_canteen_cash_movements_refund"),
            sa.CheckConstraint(
                "kind IN ('reinforcement', 'handover', 'closing_handover', 'refund', 'expense')",
                name="ck_canteen_cash_movements_kind",
            ),
            sa.CheckConstraint("amount > 0", name="ck_canteen_cash_movements_amount"),
            sa.ForeignKeyConstraint(
                ["entity_id", "cash_session_id"],
                ["canteen_cash_sessions.entity_id", "canteen_cash_sessions.id"],
                name="fk_canteen_cash_movements_cash_session",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "sale_id"],
                ["canteen_sales.entity_id", "canteen_sales.id"],
                name="fk_canteen_cash_movements_sale",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_canteen_cash_movements_cash_session",
            "canteen_cash_movements",
            ["entity_id", "cash_session_id"],
            unique=False,
        )

    if not _has_table("canteen_pack_items"):
        op.create_table(
            "canteen_pack_items",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("pack_id", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.CheckConstraint("quantity > 0 AND pack_id <> product_id", name="ck_canteen_pack_items_quantity"),
            sa.ForeignKeyConstraint(
                ["entity_id", "pack_id"],
                ["canteen_products.entity_id", "canteen_products.id"],
                name="fk_canteen_pack_items_pack",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "product_id"],
                ["canteen_products.entity_id", "canteen_products.id"],
                name="fk_canteen_pack_items_product",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("pack_id", "product_id", name="uq_canteen_pack_items_product"),
        )
        op.create_index(
            "ix_canteen_pack_items_product", "canteen_pack_items", ["entity_id", "product_id"], unique=False
        )

    if not _has_table("canteen_purchase_lines"):
        op.create_table(
            "canteen_purchase_lines",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("purchase_id", sa.Integer(), nullable=False),
            sa.Column("line_number", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("packages", sa.Integer(), nullable=False),
            sa.Column("units_per_package", sa.Integer(), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("total", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("unit_cost", sa.Numeric(precision=12, scale=4), nullable=False),
            sa.Column("import_key", sa.String(length=40), nullable=True),
            sa.CheckConstraint(
                "packages > 0 AND units_per_package > 0 AND quantity = packages * units_per_package",
                name="ck_canteen_purchase_lines_quantity",
            ),
            sa.CheckConstraint("total >= 0 AND unit_cost >= 0", name="ck_canteen_purchase_lines_values"),
            sa.ForeignKeyConstraint(
                ["entity_id", "product_id"],
                ["canteen_products.entity_id", "canteen_products.id"],
                name="fk_canteen_purchase_lines_product",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "purchase_id"],
                ["canteen_purchases.entity_id", "canteen_purchases.id"],
                name="fk_canteen_purchase_lines_purchase",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_canteen_purchase_lines_entity_id"),
            sa.UniqueConstraint("entity_id", "import_key", name="uq_canteen_purchase_lines_import_key"),
            sa.UniqueConstraint("purchase_id", "line_number", name="uq_canteen_purchase_lines_line"),
        )
        op.create_index(
            "ix_canteen_purchase_lines_product", "canteen_purchase_lines", ["entity_id", "product_id"], unique=False
        )

    if not _has_table("canteen_sale_lines"):
        op.create_table(
            "canteen_sale_lines",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("sale_id", sa.Integer(), nullable=False),
            sa.Column("line_number", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("unit_price", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column(
                "discount_amount", sa.Numeric(precision=10, scale=2), server_default=sa.text("0"), nullable=False
            ),
            sa.Column("line_total", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("unit_cost", sa.Numeric(precision=12, scale=4), nullable=True),
            sa.CheckConstraint(
                "discount_amount >= 0 AND line_total >= 0 AND line_total = quantity * unit_price - discount_amount",
                name="ck_canteen_sale_lines_total",
            ),
            sa.CheckConstraint("quantity > 0", name="ck_canteen_sale_lines_quantity"),
            sa.ForeignKeyConstraint(
                ["entity_id", "product_id"],
                ["canteen_products.entity_id", "canteen_products.id"],
                name="fk_canteen_sale_lines_product",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "sale_id"],
                ["canteen_sales.entity_id", "canteen_sales.id"],
                name="fk_canteen_sale_lines_sale",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_canteen_sale_lines_entity_id"),
            sa.UniqueConstraint("sale_id", "line_number", name="uq_canteen_sale_lines_line"),
        )
        op.create_index(
            "ix_canteen_sale_lines_product", "canteen_sale_lines", ["entity_id", "product_id"], unique=False
        )

    if not _has_table("canteen_sale_payments"):
        op.create_table(
            "canteen_sale_payments",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("sale_id", sa.Integer(), nullable=False),
            sa.Column("cash_session_id", sa.Integer(), nullable=False),
            sa.Column("payment_method_id", sa.Integer(), nullable=False),
            sa.Column("method_name", sa.String(length=80), nullable=False),
            sa.Column("is_credit", sa.Boolean(), nullable=False),
            sa.Column("goes_to_drawer", sa.Boolean(), nullable=False),
            sa.Column("amount", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("tendered_amount", sa.Numeric(precision=10, scale=2), nullable=True),
            sa.Column("change_amount", sa.Numeric(precision=10, scale=2), server_default=sa.text("0"), nullable=False),
            sa.Column("paid_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("received_by_user_id", sa.Integer(), nullable=False),
            sa.Column("received_by_name", sa.String(length=150), nullable=False),
            sa.CheckConstraint("amount > 0 AND change_amount >= 0", name="ck_canteen_sale_payments_amount"),
            sa.CheckConstraint(
                "tendered_amount IS NULL OR tendered_amount = amount + change_amount",
                name="ck_canteen_sale_payments_change",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "cash_session_id"],
                ["canteen_cash_sessions.entity_id", "canteen_cash_sessions.id"],
                name="fk_canteen_sale_payments_cash_session",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "payment_method_id"],
                ["canteen_payment_methods.entity_id", "canteen_payment_methods.id"],
                name="fk_canteen_sale_payments_method",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "sale_id"],
                ["canteen_sales.entity_id", "canteen_sales.id"],
                name="fk_canteen_sale_payments_sale",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_canteen_sale_payments_cash_session",
            "canteen_sale_payments",
            ["entity_id", "cash_session_id"],
            unique=False,
        )
        op.create_index(
            "ix_canteen_sale_payments_sale", "canteen_sale_payments", ["entity_id", "sale_id"], unique=False
        )

    if not _has_table("canteen_stock_movements"):
        op.create_table(
            "canteen_stock_movements",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(length=20), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("unit_cost", sa.Numeric(precision=12, scale=4), nullable=True),
            sa.Column("purchase_line_id", sa.Integer(), nullable=True),
            sa.Column("sale_line_id", sa.Integer(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), nullable=False),
            sa.Column("created_by_name", sa.String(length=150), nullable=False),
            sa.CheckConstraint(
                "(kind IN ('purchase', 'purchase_void')) = (purchase_line_id IS NOT NULL) AND (kind NOT IN ('sale', 'void') OR sale_line_id IS NOT NULL) AND (sale_line_id IS NULL OR kind IN ('sale', 'void', 'gift'))",
                name="ck_canteen_stock_movements_origin",
            ),
            sa.CheckConstraint(
                "kind IN ('purchase', 'purchase_void', 'sale', 'void', 'adjustment', 'loss', 'gift')",
                name="ck_canteen_stock_movements_kind",
            ),
            sa.CheckConstraint(
                "quantity <> 0 AND (kind NOT IN ('purchase', 'void') OR quantity > 0) AND (kind NOT IN ('purchase_void', 'sale', 'loss', 'gift') OR quantity < 0)",
                name="ck_canteen_stock_movements_quantity",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "product_id"],
                ["canteen_products.entity_id", "canteen_products.id"],
                name="fk_canteen_stock_movements_product",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "purchase_line_id"],
                ["canteen_purchase_lines.entity_id", "canteen_purchase_lines.id"],
                name="fk_canteen_stock_movements_purchase_line",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "sale_line_id"],
                ["canteen_sale_lines.entity_id", "canteen_sale_lines.id"],
                name="fk_canteen_stock_movements_sale_line",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id"],
                ["entities.id"],
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("purchase_line_id", "kind", name="uq_canteen_stock_movements_purchase_line"),
            sa.UniqueConstraint("sale_line_id", "product_id", "kind", name="uq_canteen_stock_movements_sale_line"),
        )
        op.create_index(
            "ix_canteen_stock_movements_product",
            "canteen_stock_movements",
            ["entity_id", "product_id", "created_at"],
            unique=False,
        )


def downgrade() -> None:
    for table_name in TABLES:
        op.drop_table(table_name)
