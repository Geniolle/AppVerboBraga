"""Tabelas do modulo Livraria: catalogo, compras, stock, vendas e caixa.

Aditiva e idempotente: so cria tabelas novas, nenhuma tabela existente muda.
Modelo e regras: docs/specs/livraria-pos-v1.md.

Revision ID: livraria01
Revises: mobile_sessions01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "livraria01"
down_revision = "mobile_sessions01"
branch_labels = None
depends_on = None

# Da ultima a criar para a primeira: cada tabela so depende das que ficam depois dela.
TABLES = (
    "bookstore_stock_movements",
    "bookstore_sale_payments",
    "bookstore_sale_lines",
    "bookstore_purchase_lines",
    "bookstore_cash_movements",
    "bookstore_sales",
    "bookstore_products",
    "bookstore_settings",
    "bookstore_purchases",
    "bookstore_payment_methods",
    "bookstore_lists",
    "bookstore_cash_sessions",
)


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _has_table("bookstore_cash_sessions"):
        op.create_table(
            "bookstore_cash_sessions",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(20), server_default=sa.text("'open'"), nullable=False),
            sa.Column("opening_amount", sa.Numeric(10, 2), nullable=False),
            sa.Column("opened_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("opened_by_user_id", sa.Integer(), nullable=False),
            sa.Column("opened_by_name", sa.String(150), nullable=False),
            sa.Column("expected_amount", sa.Numeric(10, 2), nullable=True),
            sa.Column("counted_amount", sa.Numeric(10, 2), nullable=True),
            sa.Column("count_details", sa.JSON(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("closed_by_user_id", sa.Integer(), nullable=True),
            sa.Column("closed_by_name", sa.String(150), nullable=True),
            sa.CheckConstraint(
                "status = 'open' OR (closed_at IS NOT NULL AND expected_amount IS NOT NULL AND counted_amount IS NOT NULL)",
                name="ck_bookstore_cash_sessions_closed",
            ),
            sa.CheckConstraint("status IN ('open', 'closed')", name="ck_bookstore_cash_sessions_status"),
            sa.CheckConstraint("opening_amount >= 0", name="ck_bookstore_cash_sessions_opening"),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_bookstore_cash_sessions_entity_id"),
            sa.UniqueConstraint("entity_id", "number", name="uq_bookstore_cash_sessions_number"),
        )
        op.create_index(
            "uq_bookstore_cash_sessions_open",
            "bookstore_cash_sessions",
            ["entity_id"],
            unique=True,
            postgresql_where=sa.text("status = 'open'"),
            sqlite_where=sa.text("status = 'open'"),
        )
    if not _has_table("bookstore_lists"):
        op.create_table(
            "bookstore_lists",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(20), nullable=False),
            sa.Column("name", sa.String(160), nullable=False),
            sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint("kind IN ('category', 'author', 'publisher')", name="ck_bookstore_lists_kind"),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_bookstore_lists_entity_id"),
            sa.UniqueConstraint("entity_id", "kind", "name", name="uq_bookstore_lists_name"),
        )
    if not _has_table("bookstore_payment_methods"):
        op.create_table(
            "bookstore_payment_methods",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("gives_change", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("is_credit", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("goes_to_drawer", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint("NOT (is_credit AND goes_to_drawer)", name="ck_bookstore_payment_methods_credit"),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_bookstore_payment_methods_entity_id"),
            sa.UniqueConstraint("entity_id", "name", name="uq_bookstore_payment_methods_name"),
        )
    if not _has_table("bookstore_purchases"):
        op.create_table(
            "bookstore_purchases",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("supplier_name", sa.String(160), nullable=False),
            sa.Column("purchased_on", sa.Date(), nullable=False),
            sa.Column("invoice_number", sa.String(80), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=False),
            sa.Column("created_by_name", sa.String(150), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_bookstore_purchases_entity_id"),
            sa.UniqueConstraint("entity_id", "number", name="uq_bookstore_purchases_number"),
        )
        op.create_index("ix_bookstore_purchases_entity_date", "bookstore_purchases", ["entity_id", "purchased_on"])
    if not _has_table("bookstore_settings"):
        op.create_table(
            "bookstore_settings",
            sa.Column("entity_id", sa.Integer(), autoincrement=False, nullable=False),
            sa.Column("discount_limit_percent", sa.Numeric(5, 2), server_default=sa.text("10"), nullable=False),
            sa.Column("allow_sale_without_stock", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("receipt_header", sa.Text(), nullable=True),
            sa.Column("receipt_footer", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint(
                "discount_limit_percent >= 0 AND discount_limit_percent <= 100",
                name="ck_bookstore_settings_discount",
            ),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("entity_id"),
        )
    if not _has_table("bookstore_products"):
        op.create_table(
            "bookstore_products",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("category_id", sa.Integer(), nullable=True),
            sa.Column("author_id", sa.Integer(), nullable=True),
            sa.Column("publisher_id", sa.Integer(), nullable=True),
            sa.Column("isbn", sa.String(13), nullable=True),
            sa.Column("barcode", sa.String(64), nullable=True),
            sa.Column("price", sa.Numeric(10, 2), nullable=False),
            sa.Column("cover_path", sa.String(255), nullable=True),
            sa.Column("min_stock", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("stock_quantity", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("average_cost", sa.Numeric(12, 4), server_default=sa.text("0"), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint("barcode IS NULL OR barcode <> ''", name="ck_bookstore_products_barcode"),
            sa.CheckConstraint("isbn IS NULL OR length(isbn) = 13", name="ck_bookstore_products_isbn"),
            sa.CheckConstraint(
                "price >= 0 AND min_stock >= 0 AND average_cost >= 0",
                name="ck_bookstore_products_values",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "author_id"],
                ["bookstore_lists.entity_id", "bookstore_lists.id"],
                name="fk_bookstore_products_author",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "category_id"],
                ["bookstore_lists.entity_id", "bookstore_lists.id"],
                name="fk_bookstore_products_category",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "publisher_id"],
                ["bookstore_lists.entity_id", "bookstore_lists.id"],
                name="fk_bookstore_products_publisher",
            ),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "barcode", name="uq_bookstore_products_barcode"),
            sa.UniqueConstraint("entity_id", "id", name="uq_bookstore_products_entity_id"),
            sa.UniqueConstraint("entity_id", "isbn", name="uq_bookstore_products_isbn"),
            sa.UniqueConstraint("entity_id", "number", name="uq_bookstore_products_number"),
        )
        op.create_index("ix_bookstore_products_entity_title", "bookstore_products", ["entity_id", "title"])
    if not _has_table("bookstore_sales"):
        op.create_table(
            "bookstore_sales",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("client_request_id", sa.String(36), nullable=False),
            sa.Column("status", sa.String(20), server_default=sa.text("'completed'"), nullable=False),
            sa.Column("cash_session_id", sa.Integer(), nullable=False),
            sa.Column("sold_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("seller_user_id", sa.Integer(), nullable=False),
            sa.Column("seller_name", sa.String(150), nullable=False),
            sa.Column("customer_member_id", sa.BigInteger(), nullable=True),
            sa.Column("customer_name", sa.String(150), nullable=True),
            sa.Column("customer_phone", sa.String(40), nullable=True),
            sa.Column("subtotal", sa.Numeric(10, 2), nullable=False),
            sa.Column("discount_total", sa.Numeric(10, 2), server_default=sa.text("0"), nullable=False),
            sa.Column("total", sa.Numeric(10, 2), nullable=False),
            sa.Column("external_document_number", sa.String(80), nullable=True),
            sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("voided_by_user_id", sa.Integer(), nullable=True),
            sa.Column("voided_by_name", sa.String(150), nullable=True),
            sa.Column("void_reason", sa.Text(), nullable=True),
            sa.CheckConstraint(
                "status <> 'voided' OR (voided_at IS NOT NULL AND voided_by_user_id IS NOT NULL AND void_reason IS NOT NULL)",
                name="ck_bookstore_sales_voided",
            ),
            sa.CheckConstraint("status IN ('completed', 'voided')", name="ck_bookstore_sales_status"),
            sa.CheckConstraint(
                "discount_total >= 0 AND total >= 0 AND total = subtotal - discount_total",
                name="ck_bookstore_sales_totals",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "cash_session_id"],
                ["bookstore_cash_sessions.entity_id", "bookstore_cash_sessions.id"],
                name="fk_bookstore_sales_cash_session",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "customer_member_id"],
                ["entity_members.entity_id", "entity_members.id"],
                name="fk_bookstore_sales_customer",
            ),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "client_request_id", name="uq_bookstore_sales_client_request"),
            sa.UniqueConstraint("entity_id", "id", name="uq_bookstore_sales_entity_id"),
            sa.UniqueConstraint("entity_id", "number", name="uq_bookstore_sales_number"),
        )
        op.create_index("ix_bookstore_sales_cash_session", "bookstore_sales", ["entity_id", "cash_session_id"])
        op.create_index("ix_bookstore_sales_entity_date", "bookstore_sales", ["entity_id", "sold_at"])
    if not _has_table("bookstore_cash_movements"):
        op.create_table(
            "bookstore_cash_movements",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("cash_session_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(20), nullable=False),
            sa.Column("amount", sa.Numeric(10, 2), nullable=False),
            sa.Column("sale_id", sa.Integer(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), nullable=False),
            sa.Column("created_by_name", sa.String(150), nullable=False),
            sa.CheckConstraint("kind <> 'refund' OR sale_id IS NOT NULL", name="ck_bookstore_cash_movements_refund"),
            sa.CheckConstraint(
                "kind IN ('reinforcement', 'handover', 'refund')",
                name="ck_bookstore_cash_movements_kind",
            ),
            sa.CheckConstraint("amount > 0", name="ck_bookstore_cash_movements_amount"),
            sa.ForeignKeyConstraint(
                ["entity_id", "cash_session_id"],
                ["bookstore_cash_sessions.entity_id", "bookstore_cash_sessions.id"],
                name="fk_bookstore_cash_movements_cash_session",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "sale_id"],
                ["bookstore_sales.entity_id", "bookstore_sales.id"],
                name="fk_bookstore_cash_movements_sale",
            ),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_bookstore_cash_movements_cash_session",
            "bookstore_cash_movements",
            ["entity_id", "cash_session_id"],
        )
    if not _has_table("bookstore_purchase_lines"):
        op.create_table(
            "bookstore_purchase_lines",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("purchase_id", sa.Integer(), nullable=False),
            sa.Column("line_number", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("cover_price", sa.Numeric(10, 2), nullable=False),
            sa.Column("discount_percent", sa.Numeric(5, 2), server_default=sa.text("0"), nullable=False),
            sa.Column("unit_cost", sa.Numeric(12, 4), nullable=False),
            sa.CheckConstraint(
                "cover_price >= 0 AND unit_cost >= 0 AND discount_percent >= 0 AND discount_percent <= 100",
                name="ck_bookstore_purchase_lines_values",
            ),
            sa.CheckConstraint("quantity > 0", name="ck_bookstore_purchase_lines_quantity"),
            sa.ForeignKeyConstraint(
                ["entity_id", "product_id"],
                ["bookstore_products.entity_id", "bookstore_products.id"],
                name="fk_bookstore_purchase_lines_product",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "purchase_id"],
                ["bookstore_purchases.entity_id", "bookstore_purchases.id"],
                name="fk_bookstore_purchase_lines_purchase",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_bookstore_purchase_lines_entity_id"),
            sa.UniqueConstraint("purchase_id", "line_number", name="uq_bookstore_purchase_lines_line"),
        )
        op.create_index("ix_bookstore_purchase_lines_product", "bookstore_purchase_lines", ["entity_id", "product_id"])
    if not _has_table("bookstore_sale_lines"):
        op.create_table(
            "bookstore_sale_lines",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("sale_id", sa.Integer(), nullable=False),
            sa.Column("line_number", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("unit_price", sa.Numeric(10, 2), nullable=False),
            sa.Column("discount_amount", sa.Numeric(10, 2), server_default=sa.text("0"), nullable=False),
            sa.Column("line_total", sa.Numeric(10, 2), nullable=False),
            sa.Column("unit_cost", sa.Numeric(12, 4), nullable=False),
            sa.CheckConstraint(
                "discount_amount >= 0 AND line_total >= 0 AND line_total = quantity * unit_price - discount_amount",
                name="ck_bookstore_sale_lines_total",
            ),
            sa.CheckConstraint("quantity > 0", name="ck_bookstore_sale_lines_quantity"),
            sa.ForeignKeyConstraint(
                ["entity_id", "product_id"],
                ["bookstore_products.entity_id", "bookstore_products.id"],
                name="fk_bookstore_sale_lines_product",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "sale_id"],
                ["bookstore_sales.entity_id", "bookstore_sales.id"],
                name="fk_bookstore_sale_lines_sale",
            ),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("entity_id", "id", name="uq_bookstore_sale_lines_entity_id"),
            sa.UniqueConstraint("sale_id", "line_number", name="uq_bookstore_sale_lines_line"),
        )
        op.create_index("ix_bookstore_sale_lines_product", "bookstore_sale_lines", ["entity_id", "product_id"])
    if not _has_table("bookstore_sale_payments"):
        op.create_table(
            "bookstore_sale_payments",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("sale_id", sa.Integer(), nullable=False),
            sa.Column("cash_session_id", sa.Integer(), nullable=False),
            sa.Column("payment_method_id", sa.Integer(), nullable=False),
            sa.Column("method_name", sa.String(80), nullable=False),
            sa.Column("is_credit", sa.Boolean(), nullable=False),
            sa.Column("goes_to_drawer", sa.Boolean(), nullable=False),
            sa.Column("amount", sa.Numeric(10, 2), nullable=False),
            sa.Column("tendered_amount", sa.Numeric(10, 2), nullable=True),
            sa.Column("change_amount", sa.Numeric(10, 2), server_default=sa.text("0"), nullable=False),
            sa.Column("paid_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("received_by_user_id", sa.Integer(), nullable=False),
            sa.Column("received_by_name", sa.String(150), nullable=False),
            sa.CheckConstraint("amount > 0 AND change_amount >= 0", name="ck_bookstore_sale_payments_amount"),
            sa.CheckConstraint(
                "tendered_amount IS NULL OR tendered_amount = amount + change_amount",
                name="ck_bookstore_sale_payments_change",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "cash_session_id"],
                ["bookstore_cash_sessions.entity_id", "bookstore_cash_sessions.id"],
                name="fk_bookstore_sale_payments_cash_session",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "payment_method_id"],
                ["bookstore_payment_methods.entity_id", "bookstore_payment_methods.id"],
                name="fk_bookstore_sale_payments_method",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "sale_id"],
                ["bookstore_sales.entity_id", "bookstore_sales.id"],
                name="fk_bookstore_sale_payments_sale",
            ),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_bookstore_sale_payments_cash_session",
            "bookstore_sale_payments",
            ["entity_id", "cash_session_id"],
        )
        op.create_index("ix_bookstore_sale_payments_sale", "bookstore_sale_payments", ["entity_id", "sale_id"])
    if not _has_table("bookstore_stock_movements"):
        op.create_table(
            "bookstore_stock_movements",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(20), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("unit_cost", sa.Numeric(12, 4), nullable=False),
            sa.Column("purchase_line_id", sa.Integer(), nullable=True),
            sa.Column("sale_line_id", sa.Integer(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), nullable=False),
            sa.Column("created_by_name", sa.String(150), nullable=False),
            sa.CheckConstraint(
                "(kind = 'purchase') = (purchase_line_id IS NOT NULL) AND (kind IN ('sale', 'void')) = (sale_line_id IS NOT NULL)",
                name="ck_bookstore_stock_movements_origin",
            ),
            sa.CheckConstraint(
                "kind IN ('purchase', 'sale', 'void', 'adjustment', 'loss', 'gift')",
                name="ck_bookstore_stock_movements_kind",
            ),
            sa.CheckConstraint(
                "quantity <> 0 AND (kind NOT IN ('purchase', 'void') OR quantity > 0) AND (kind NOT IN ('sale', 'loss', 'gift') OR quantity < 0)",
                name="ck_bookstore_stock_movements_quantity",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "product_id"],
                ["bookstore_products.entity_id", "bookstore_products.id"],
                name="fk_bookstore_stock_movements_product",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "purchase_line_id"],
                ["bookstore_purchase_lines.entity_id", "bookstore_purchase_lines.id"],
                name="fk_bookstore_stock_movements_purchase_line",
            ),
            sa.ForeignKeyConstraint(
                ["entity_id", "sale_line_id"],
                ["bookstore_sale_lines.entity_id", "bookstore_sale_lines.id"],
                name="fk_bookstore_stock_movements_sale_line",
            ),
            sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("purchase_line_id", "kind", name="uq_bookstore_stock_movements_purchase_line"),
            sa.UniqueConstraint("sale_line_id", "kind", name="uq_bookstore_stock_movements_sale_line"),
        )
        op.create_index(
            "ix_bookstore_stock_movements_product",
            "bookstore_stock_movements",
            ["entity_id", "product_id", "created_at"],
        )


def downgrade() -> None:
    for table_name in TABLES:
        op.drop_table(table_name)
