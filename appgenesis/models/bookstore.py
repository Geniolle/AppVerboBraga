"""Tabelas do modulo Livraria (docs/specs/livraria-pos-v1.md).

Regras que valem em todas:
- entity_id em todas as linhas; as ligacoes entre tabelas levam o entity_id, por isso a base de dados
  recusa ligar dados de entidades diferentes. As pessoas sao a excecao: levam a entidade delas, que pode ser
  outra que compre nesta loja (docs/specs/livraria-entidades-v1.md).
- `id` e interno. `number` e o numero que se mostra, sequencial por entidade.
- Precos e totais em Numeric(10, 2). Custos em Numeric(12, 4), para a media nao perder centimos.
- Quem fez fica com o id e o nome do momento, sem chave estrangeira para users (como nos transportes).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from appgenesis.models.base import Base, TimestampMixin

BOOK_LIST_KINDS = ("category", "author", "publisher")
# Os fornecedores nao se ligam ao livro: tem o site onde se procuram o ISBN e a capa.
LIST_KINDS = (*BOOK_LIST_KINDS, "supplier")
# void devolve uma venda anulada ao stock; purchase_void retira uma compra anulada.
STOCK_MOVEMENT_KINDS = ("purchase", "purchase_void", "sale", "void", "adjustment", "loss", "gift")
# Dinheiro entregue a Tesouraria: durante a caixa, ou no fecho, depois de contar.
HANDOVER_KINDS = ("handover", "closing_handover")
CASH_MOVEMENT_KINDS = ("reinforcement", *HANDOVER_KINDS, "refund")
CHECKIN_SHOPS = ("livraria", "cantina")
SALE_STATUSES = ("completed", "voided")
# earn e voucher_void somam; earn_void e voucher tiram.
POINT_KINDS = ("earn", "earn_void", "voucher", "voucher_void")
CASH_SESSION_STATUSES = ("open", "closed")
CAMPAIGN_KINDS = ("discount", "points", "notice")

MONEY = Numeric(10, 2)
COST = Numeric(12, 4)
PERCENT = Numeric(5, 2)


def sale_document(number: int) -> str:
    """O numero de documento de uma venda, com 10 caracteres: VS (Verbo Shop) e oito algarismos.

    O prefixo diz a origem do documento numa auditoria: nunca muda, nem se usa noutro tipo de documento.
    """
    return f"VS{number:08d}"


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _entity_fk(column: str, table: str, name: str, **kwargs: Any) -> ForeignKeyConstraint:
    """Ligacao a outra tabela, sempre dentro da mesma entidade."""
    return ForeignKeyConstraint(["entity_id", column], [f"{table}.entity_id", f"{table}.id"], name=name, **kwargs)


def _person_fk(entity: str, member: str, name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint([entity, member], ["entity_members.entity_id", "entity_members.id"], name=name)


# ###################################################################################
# (1) CONFIGURACAO DA LOJA
# ###################################################################################


class BookstoreSettings(TimestampMixin, Base):
    """Uma linha por entidade. Sem linha valem os valores por omissao destas colunas."""

    __tablename__ = "bookstore_settings"

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True, autoincrement=False)
    discount_limit_percent: Mapped[Decimal] = mapped_column(
        PERCENT, nullable=False, default=Decimal("10"), server_default=text("10")
    )
    allow_sale_without_stock: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # Vazios: o nome e o logotipo da entidade.
    store_name: Mapped[Optional[str]] = mapped_column(String(80))
    logo_path: Mapped[Optional[str]] = mapped_column(String(255))
    receipt_header: Mapped[Optional[str]] = mapped_column(Text)
    receipt_footer: Mapped[Optional[str]] = mapped_column(Text)
    # Com impressora, o ponto de venda tambem imprime o comprovativo.
    receipt_printing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    # Check-in, pontos e vouchers: docs/specs/livraria-pontos-v1.md
    points_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    points_per_euro: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    points_per_book: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    voucher_points: Mapped[int] = mapped_column(Integer, nullable=False, default=100, server_default=text("100"))
    voucher_value: Mapped[Decimal] = mapped_column(
        MONEY, nullable=False, default=Decimal("5"), server_default=text("5")
    )
    voucher_minimum: Mapped[Decimal] = mapped_column(
        MONEY, nullable=False, default=Decimal("10"), server_default=text("10")
    )
    voucher_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90, server_default=text("90"))

    __table_args__ = (
        # Com a compra minima acima do valor do voucher, uma venda nunca fica a zero.
        CheckConstraint(
            "points_per_euro >= 0 AND points_per_book >= 0 AND points_per_euro + points_per_book > 0 "
            "AND voucher_points > 0 AND voucher_value > 0 AND voucher_minimum > voucher_value AND voucher_days > 0",
            name="ck_bookstore_settings_points",
        ),
        CheckConstraint(
            "discount_limit_percent >= 0 AND discount_limit_percent <= 100", name="ck_bookstore_settings_discount"
        ),
    )


class BookstoreList(TimestampMixin, Base):
    """Categorias, autores, editoras e fornecedores."""

    __tablename__ = "bookstore_lists"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    website: Mapped[str | None] = mapped_column(String(255))
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_bookstore_lists_entity_id"),
        UniqueConstraint("entity_id", "kind", "name", name="uq_bookstore_lists_name"),
        CheckConstraint(_in("kind", LIST_KINDS), name="ck_bookstore_lists_kind"),
        CheckConstraint("website IS NULL OR kind = 'supplier'", name="ck_bookstore_lists_website"),
    )


class BookstorePaymentMethod(TimestampMixin, Base):
    __tablename__ = "bookstore_payment_methods"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    gives_change: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    is_credit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    goes_to_drawer: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_bookstore_payment_methods_entity_id"),
        UniqueConstraint("entity_id", "name", name="uq_bookstore_payment_methods_name"),
        CheckConstraint("NOT (is_credit AND goes_to_drawer)", name="ck_bookstore_payment_methods_credit"),
    )


# ###################################################################################
# (2) CATALOGO
# ###################################################################################


class BookstoreProduct(TimestampMixin, Base):
    """stock_quantity e average_cost so mudam com um movimento de stock, na mesma transacao."""

    __tablename__ = "bookstore_products"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category_id: Mapped[Optional[int]] = mapped_column(Integer)
    author_id: Mapped[Optional[int]] = mapped_column(Integer)
    publisher_id: Mapped[Optional[int]] = mapped_column(Integer)
    # Sem ISBN ou codigo de barras fica NULL, nunca texto vazio (senao so um artigo podia nao ter).
    isbn: Mapped[Optional[str]] = mapped_column(String(13))
    barcode: Mapped[Optional[str]] = mapped_column(String(64))
    price: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    cover_path: Mapped[Optional[str]] = mapped_column(String(255))
    min_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    # Pode ficar negativo quando a entidade permite vender sem stock.
    stock_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    average_cost: Mapped[Decimal] = mapped_column(COST, nullable=False, default=Decimal("0"), server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_bookstore_products_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_bookstore_products_number"),
        UniqueConstraint("entity_id", "isbn", name="uq_bookstore_products_isbn"),
        UniqueConstraint("entity_id", "barcode", name="uq_bookstore_products_barcode"),
        _entity_fk("category_id", "bookstore_lists", "fk_bookstore_products_category"),
        _entity_fk("author_id", "bookstore_lists", "fk_bookstore_products_author"),
        _entity_fk("publisher_id", "bookstore_lists", "fk_bookstore_products_publisher"),
        CheckConstraint("isbn IS NULL OR length(isbn) = 13", name="ck_bookstore_products_isbn"),
        CheckConstraint("barcode IS NULL OR barcode <> ''", name="ck_bookstore_products_barcode"),
        CheckConstraint("price >= 0 AND min_stock >= 0 AND average_cost >= 0", name="ck_bookstore_products_values"),
        Index("ix_bookstore_products_entity_title", "entity_id", "title"),
    )


# ###################################################################################
# (3) COMPRAS
# ###################################################################################


class BookstorePurchase(TimestampMixin, Base):
    """As linhas nao mudam depois de gravadas: uma compra errada anula-se, com autor e motivo."""

    __tablename__ = "bookstore_purchases"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    supplier_name: Mapped[str] = mapped_column(String(160), nullable=False)
    purchased_on: Mapped[date] = mapped_column(Date, nullable=False)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(80))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(150), nullable=False)
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    voided_by_user_id: Mapped[Optional[int]] = mapped_column(Integer)
    voided_by_name: Mapped[Optional[str]] = mapped_column(String(150))
    void_reason: Mapped[Optional[str]] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_bookstore_purchases_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_bookstore_purchases_number"),
        CheckConstraint(
            "voided_at IS NULL OR (voided_by_user_id IS NOT NULL AND voided_by_name IS NOT NULL AND void_reason IS NOT NULL)",
            name="ck_bookstore_purchases_voided",
        ),
        Index("ix_bookstore_purchases_entity_date", "entity_id", "purchased_on"),
    )


class BookstorePurchaseLine(Base):
    __tablename__ = "bookstore_purchase_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    purchase_id: Mapped[int] = mapped_column(Integer, nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    cover_price: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    discount_percent: Mapped[Decimal] = mapped_column(
        PERCENT, nullable=False, default=Decimal("0"), server_default=text("0")
    )
    unit_cost: Mapped[Decimal] = mapped_column(COST, nullable=False)
    # Linha da folha AppVerboShop de onde veio: importar outra vez nao a repete.
    import_key: Mapped[Optional[str]] = mapped_column(String(40))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_bookstore_purchase_lines_entity_id"),
        UniqueConstraint("entity_id", "import_key", name="uq_bookstore_purchase_lines_import_key"),
        UniqueConstraint("purchase_id", "line_number", name="uq_bookstore_purchase_lines_line"),
        _entity_fk("purchase_id", "bookstore_purchases", "fk_bookstore_purchase_lines_purchase", ondelete="CASCADE"),
        _entity_fk("product_id", "bookstore_products", "fk_bookstore_purchase_lines_product"),
        CheckConstraint("quantity > 0", name="ck_bookstore_purchase_lines_quantity"),
        CheckConstraint(
            "cover_price >= 0 AND unit_cost >= 0 AND discount_percent >= 0 AND discount_percent <= 100",
            name="ck_bookstore_purchase_lines_values",
        ),
        Index("ix_bookstore_purchase_lines_product", "entity_id", "product_id"),
    )


# ###################################################################################
# (4) CAIXA
# ###################################################################################


class BookstoreCashSession(Base):
    """Da abertura ao fecho da caixa. Uma entidade tem no maximo uma aberta."""

    __tablename__ = "bookstore_cash_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open", server_default=text("'open'"))
    opening_amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    opened_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    opened_by_name: Mapped[str] = mapped_column(String(150), nullable=False)
    # Preenchidos no fecho.
    expected_amount: Mapped[Optional[Decimal]] = mapped_column(MONEY)
    counted_amount: Mapped[Optional[Decimal]] = mapped_column(MONEY)
    count_details: Mapped[Optional[dict]] = mapped_column(JSON)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    closed_by_user_id: Mapped[Optional[int]] = mapped_column(Integer)
    closed_by_name: Mapped[Optional[str]] = mapped_column(String(150))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_bookstore_cash_sessions_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_bookstore_cash_sessions_number"),
        CheckConstraint(_in("status", CASH_SESSION_STATUSES), name="ck_bookstore_cash_sessions_status"),
        CheckConstraint("opening_amount >= 0", name="ck_bookstore_cash_sessions_opening"),
        CheckConstraint(
            "status = 'open' OR (closed_at IS NOT NULL AND expected_amount IS NOT NULL AND counted_amount IS NOT NULL)",
            name="ck_bookstore_cash_sessions_closed",
        ),
        Index(
            "uq_bookstore_cash_sessions_open",
            "entity_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
            sqlite_where=text("status = 'open'"),
        ),
    )


# ###################################################################################
# (5) VENDAS
# ###################################################################################


class BookstoreSale(Base):
    """Uma venda nunca se apaga: anula-se, com autor e motivo."""

    __tablename__ = "bookstore_sales"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    # Criado no ecra do POS: repetir o envio encontra a mesma venda, em vez de criar outra.
    client_request_id: Mapped[str] = mapped_column(String(36), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="completed", server_default=text("'completed'")
    )
    cash_session_id: Mapped[int] = mapped_column(Integer, nullable=False)
    sold_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    seller_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    seller_name: Mapped[str] = mapped_column(String(150), nullable=False)
    # Cliente: ou uma pessoa, com a entidade dela (sem copiar os dados), ou so nome e telefone.
    customer_entity_id: Mapped[Optional[int]] = mapped_column(Integer)
    customer_member_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    customer_name: Mapped[Optional[str]] = mapped_column(String(150))
    customer_phone: Mapped[Optional[str]] = mapped_column(String(40))
    subtotal: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    discount_total: Mapped[Decimal] = mapped_column(
        MONEY, nullable=False, default=Decimal("0"), server_default=text("0")
    )
    total: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    # Numero do documento emitido no programa de faturacao atual.
    external_document_number: Mapped[Optional[str]] = mapped_column(String(80))
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    voided_by_user_id: Mapped[Optional[int]] = mapped_column(Integer)
    voided_by_name: Mapped[Optional[str]] = mapped_column(String(150))
    void_reason: Mapped[Optional[str]] = mapped_column(Text)
    # A caixa aberta quando se anulou: e nela que a devolucao conta, mesmo que a venda seja de outra ja fechada.
    voided_cash_session_id: Mapped[Optional[int]] = mapped_column(Integer)
    checkin_id: Mapped[Optional[int]] = mapped_column(Integer)
    voucher_id: Mapped[Optional[int]] = mapped_column(Integer)
    # Os pontos que esta venda da, fixados no momento. Entram no saldo quando fica toda paga.
    points: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))

    @property
    def document_number(self) -> str:
        return sale_document(self.number)

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_bookstore_sales_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_bookstore_sales_number"),
        UniqueConstraint("entity_id", "client_request_id", name="uq_bookstore_sales_client_request"),
        _entity_fk("cash_session_id", "bookstore_cash_sessions", "fk_bookstore_sales_cash_session"),
        UniqueConstraint("entity_id", "checkin_id", name="uq_bookstore_sales_checkin"),
        _person_fk("customer_entity_id", "customer_member_id", "fk_bookstore_sales_customer"),
        CheckConstraint(
            "(customer_entity_id IS NULL) = (customer_member_id IS NULL)", name="ck_bookstore_sales_person"),
        _entity_fk("checkin_id", "bookstore_checkins", "fk_bookstore_sales_checkin"),
        _entity_fk("voucher_id", "bookstore_vouchers", "fk_bookstore_sales_voucher"),
        _entity_fk("voided_cash_session_id", "bookstore_cash_sessions", "fk_bookstore_sales_voided_cash_session"),
        CheckConstraint(_in("status", SALE_STATUSES), name="ck_bookstore_sales_status"),
        CheckConstraint(
            "discount_total >= 0 AND total >= 0 AND total = subtotal - discount_total", name="ck_bookstore_sales_totals"
        ),
        CheckConstraint(
            "status <> 'voided' OR (voided_at IS NOT NULL AND voided_by_user_id IS NOT NULL AND void_reason IS NOT NULL "
            "AND voided_cash_session_id IS NOT NULL)",
            name="ck_bookstore_sales_voided",
        ),
        CheckConstraint("points >= 0", name="ck_bookstore_sales_points"),
        Index("ix_bookstore_sales_entity_date", "entity_id", "sold_at"),
        Index("ix_bookstore_sales_cash_session", "entity_id", "cash_session_id"),
        Index("ix_bookstore_sales_voided_cash_session", "entity_id", "voided_cash_session_id"),
    )


class BookstoreSaleLine(Base):
    """Titulo, preco e custo do momento da venda: mudar o catalogo nao muda o historico."""

    __tablename__ = "bookstore_sale_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    sale_id: Mapped[int] = mapped_column(Integer, nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(
        MONEY, nullable=False, default=Decimal("0"), server_default=text("0")
    )
    # A parte do voucher, ja incluida em discount_amount.
    voucher_amount: Mapped[Decimal] = mapped_column(
        MONEY, nullable=False, default=Decimal("0"), server_default=text("0")
    )
    # A campanha que deu o desconto desta linha, com o nome desse dia.
    campaign_name: Mapped[Optional[str]] = mapped_column(String(80))
    line_total: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(COST, nullable=False)

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_bookstore_sale_lines_entity_id"),
        UniqueConstraint("sale_id", "line_number", name="uq_bookstore_sale_lines_line"),
        _entity_fk("sale_id", "bookstore_sales", "fk_bookstore_sale_lines_sale"),
        _entity_fk("product_id", "bookstore_products", "fk_bookstore_sale_lines_product"),
        CheckConstraint("quantity > 0", name="ck_bookstore_sale_lines_quantity"),
        CheckConstraint(
            "discount_amount >= 0 AND line_total >= 0 AND line_total = quantity * unit_price - discount_amount",
            name="ck_bookstore_sale_lines_total",
        ),
        CheckConstraint(
            "voucher_amount >= 0 AND voucher_amount <= discount_amount", name="ck_bookstore_sale_lines_voucher"
        ),
        Index("ix_bookstore_sale_lines_product", "entity_id", "product_id"),
    )


class BookstoreSalePayment(Base):
    """Uma venda a credito recebe aqui os pagamentos seguintes, na caixa aberta nesse dia."""

    __tablename__ = "bookstore_sale_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    sale_id: Mapped[int] = mapped_column(Integer, nullable=False)
    cash_session_id: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_method_id: Mapped[int] = mapped_column(Integer, nullable=False)
    # Copia da forma de pagamento desse dia: mudar a configuracao nao muda caixas ja fechadas.
    method_name: Mapped[str] = mapped_column(String(80), nullable=False)
    is_credit: Mapped[bool] = mapped_column(Boolean, nullable=False)
    goes_to_drawer: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Valor que paga a venda. O troco nunca conta aqui.
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    tendered_amount: Mapped[Optional[Decimal]] = mapped_column(MONEY)
    change_amount: Mapped[Decimal] = mapped_column(
        MONEY, nullable=False, default=Decimal("0"), server_default=text("0")
    )
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    received_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    received_by_name: Mapped[str] = mapped_column(String(150), nullable=False)

    __table_args__ = (
        _entity_fk("sale_id", "bookstore_sales", "fk_bookstore_sale_payments_sale"),
        _entity_fk("cash_session_id", "bookstore_cash_sessions", "fk_bookstore_sale_payments_cash_session"),
        _entity_fk("payment_method_id", "bookstore_payment_methods", "fk_bookstore_sale_payments_method"),
        CheckConstraint("amount > 0 AND change_amount >= 0", name="ck_bookstore_sale_payments_amount"),
        CheckConstraint(
            "tendered_amount IS NULL OR tendered_amount = amount + change_amount",
            name="ck_bookstore_sale_payments_change",
        ),
        Index("ix_bookstore_sale_payments_sale", "entity_id", "sale_id"),
        Index("ix_bookstore_sale_payments_cash_session", "entity_id", "cash_session_id"),
    )


# ###################################################################################
# (6) MOVIMENTOS
# ###################################################################################


class BookstoreCashMovement(Base):
    """Dinheiro que entra ou sai da gaveta sem ser venda. O valor e sempre positivo; o tipo da o sentido."""

    __tablename__ = "bookstore_cash_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    cash_session_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    # Venda anulada que deu origem a devolucao.
    sale_id: Mapped[Optional[int]] = mapped_column(Integer)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(150), nullable=False)
    # So nas entregas a Tesouraria, quando outra pessoa confirma o que recebeu.
    received_amount: Mapped[Optional[Decimal]] = mapped_column(MONEY)
    received_notes: Mapped[Optional[str]] = mapped_column(Text)
    received_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    received_by_user_id: Mapped[Optional[int]] = mapped_column(Integer)
    received_by_name: Mapped[Optional[str]] = mapped_column(String(150))

    __table_args__ = (
        _entity_fk("cash_session_id", "bookstore_cash_sessions", "fk_bookstore_cash_movements_cash_session"),
        _entity_fk("sale_id", "bookstore_sales", "fk_bookstore_cash_movements_sale"),
        CheckConstraint(_in("kind", CASH_MOVEMENT_KINDS), name="ck_bookstore_cash_movements_kind"),
        CheckConstraint("amount > 0", name="ck_bookstore_cash_movements_amount"),
        CheckConstraint("kind <> 'refund' OR sale_id IS NOT NULL", name="ck_bookstore_cash_movements_refund"),
        CheckConstraint(
            "(received_at IS NULL AND received_amount IS NULL AND received_by_user_id IS NULL "
            f"AND received_by_name IS NULL) OR ({_in('kind', HANDOVER_KINDS)} AND received_at IS NOT NULL "
            "AND received_amount IS NOT NULL AND received_amount >= 0 AND received_by_user_id IS NOT NULL "
            "AND received_by_name IS NOT NULL AND received_by_user_id <> created_by_user_id "
            "AND (received_amount = amount OR received_notes IS NOT NULL))",
            name="ck_bookstore_cash_movements_received",
        ),
        Index("ix_bookstore_cash_movements_cash_session", "entity_id", "cash_session_id"),
    )


class BookstoreStockMovement(Base):
    """Cada entrada (positiva) ou saida (negativa). O stock de um livro e a soma destas linhas."""

    __tablename__ = "bookstore_stock_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(COST, nullable=False)
    purchase_line_id: Mapped[Optional[int]] = mapped_column(Integer)
    sale_line_id: Mapped[Optional[int]] = mapped_column(Integer)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(150), nullable=False)

    __table_args__ = (
        # Uma linha de venda sai do stock uma vez e, se for anulada, volta uma vez.
        UniqueConstraint("sale_line_id", "kind", name="uq_bookstore_stock_movements_sale_line"),
        UniqueConstraint("purchase_line_id", "kind", name="uq_bookstore_stock_movements_purchase_line"),
        _entity_fk("product_id", "bookstore_products", "fk_bookstore_stock_movements_product"),
        _entity_fk("purchase_line_id", "bookstore_purchase_lines", "fk_bookstore_stock_movements_purchase_line"),
        _entity_fk("sale_line_id", "bookstore_sale_lines", "fk_bookstore_stock_movements_sale_line"),
        CheckConstraint(_in("kind", STOCK_MOVEMENT_KINDS), name="ck_bookstore_stock_movements_kind"),
        CheckConstraint(
            "quantity <> 0 AND (kind NOT IN ('purchase', 'void') OR quantity > 0) "
            "AND (kind NOT IN ('purchase_void', 'sale', 'loss', 'gift') OR quantity < 0)",
            name="ck_bookstore_stock_movements_quantity",
        ),
        CheckConstraint(
            "(kind IN ('purchase', 'purchase_void')) = (purchase_line_id IS NOT NULL) "
            "AND (kind IN ('sale', 'void')) = (sale_line_id IS NOT NULL)",
            name="ck_bookstore_stock_movements_origin",
        ),
        Index("ix_bookstore_stock_movements_product", "entity_id", "product_id", "created_at"),
    )


# ###################################################################################
# (7) CHECK-IN, PONTOS E VOUCHERS: docs/specs/livraria-pontos-v1.md
# ###################################################################################
class BookstoreCheckin(Base):
    """Um QR Code do ponto de venda. Do codigo so fica o hash. A Cantina usa a mesma tabela, com shop "cantina"."""

    __tablename__ = "bookstore_checkins"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    shop: Mapped[str] = mapped_column(
        String(20), nullable=False, default="livraria", server_default=text("'livraria'")
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(150), nullable=False)
    # Ate quando se pode confirmar; depois de confirmado, ate quando se pode usar numa venda.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    member_entity_id: Mapped[Optional[int]] = mapped_column(Integer)
    member_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    claimed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_bookstore_checkins_entity_id"),
        UniqueConstraint("token_hash", name="uq_bookstore_checkins_token"),
        _person_fk("member_entity_id", "member_id", "fk_bookstore_checkins_member"),
        CheckConstraint(_in("shop", CHECKIN_SHOPS), name="ck_bookstore_checkins_shop"),
        CheckConstraint("(member_entity_id IS NULL) = (member_id IS NULL)", name="ck_bookstore_checkins_person"),
        CheckConstraint("(member_id IS NULL) = (claimed_at IS NULL)", name="ck_bookstore_checkins_claimed"),
    )


class BookstoreVoucher(Base):
    """Valor, compra minima e validade sao os do dia em que saiu."""

    __tablename__ = "bookstore_vouchers"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    member_entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    member_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    points: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    minimum: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_bookstore_vouchers_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_bookstore_vouchers_number"),
        _person_fk("member_entity_id", "member_id", "fk_bookstore_vouchers_member"),
        CheckConstraint("points > 0 AND amount > 0 AND minimum > amount", name="ck_bookstore_vouchers_values"),
        CheckConstraint("used_at IS NULL OR cancelled_at IS NULL", name="ck_bookstore_vouchers_state"),
        Index("ix_bookstore_vouchers_member", "entity_id", "member_entity_id", "member_id"),
    )


class BookstorePoint(Base):
    """Extrato dos pontos. O saldo e a soma, e pode ficar negativo depois de anular uma venda."""

    __tablename__ = "bookstore_points"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    member_entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    member_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    points: Mapped[int] = mapped_column(Integer, nullable=False)
    sale_id: Mapped[Optional[int]] = mapped_column(Integer)
    voucher_id: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("entity_id", "sale_id", "kind", name="uq_bookstore_points_sale"),
        UniqueConstraint("entity_id", "voucher_id", "kind", name="uq_bookstore_points_voucher"),
        _person_fk("member_entity_id", "member_id", "fk_bookstore_points_member"),
        _entity_fk("sale_id", "bookstore_sales", "fk_bookstore_points_sale"),
        _entity_fk("voucher_id", "bookstore_vouchers", "fk_bookstore_points_voucher"),
        CheckConstraint(_in("kind", POINT_KINDS), name="ck_bookstore_points_kind"),
        CheckConstraint(
            "(kind IN ('earn', 'voucher_void') AND points > 0) OR (kind IN ('earn_void', 'voucher') AND points < 0)",
            name="ck_bookstore_points_sign",
        ),
        CheckConstraint(
            "(kind IN ('earn', 'earn_void') AND sale_id IS NOT NULL AND voucher_id IS NULL) "
            "OR (kind IN ('voucher', 'voucher_void') AND voucher_id IS NOT NULL AND sale_id IS NULL)",
            name="ck_bookstore_points_origin",
        ),
        Index("ix_bookstore_points_member", "entity_id", "member_entity_id", "member_id"),
    )


# ###################################################################################
# (8) CAMPANHAS: docs/specs/livraria-campanhas-v1.md
# ###################################################################################
class BookstoreCampaign(TimestampMixin, Base):
    """value: a percentagem de desconto, ou por quanto se multiplicam os pontos. Um aviso nao tem valor."""

    __tablename__ = "bookstore_campaigns"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    message: Mapped[Optional[str]] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    value: Mapped[Optional[Decimal]] = mapped_column(PERCENT)
    # So os livros desta categoria. Vazio: todos.
    category_id: Mapped[Optional[int]] = mapped_column(Integer)
    only_checkin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    # Dias de Lisboa, os dois incluidos.
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        _entity_fk("category_id", "bookstore_lists", "fk_bookstore_campaigns_category"),
        CheckConstraint(_in("kind", CAMPAIGN_KINDS), name="ck_bookstore_campaigns_kind"),
        CheckConstraint(
            "(kind = 'discount' AND value > 0 AND value < 100) OR (kind = 'points' AND value >= 2 AND value <= 10) "
            "OR (kind = 'notice' AND value IS NULL AND category_id IS NULL AND message IS NOT NULL)",
            name="ck_bookstore_campaigns_value",
        ),
        CheckConstraint("ends_on >= starts_on", name="ck_bookstore_campaigns_dates"),
        Index("ix_bookstore_campaigns_dates", "entity_id", "ends_on"),
    )


# ###################################################################################
# (9) ENTIDADES QUE COMPRAM NESTA LOJA: docs/specs/livraria-entidades-v1.md
# ###################################################################################
class BookstoreBuyerEntity(Base):
    """Uma entidade compra numa so loja: a app sabe sempre qual mostrar."""

    __tablename__ = "bookstore_buyer_entities"

    buyer_entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True, autoincrement=False)
    store_entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)

    __table_args__ = (
        CheckConstraint("store_entity_id <> buyer_entity_id", name="ck_bookstore_buyer_entities_other"),
    )
