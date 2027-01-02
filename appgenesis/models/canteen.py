"""Tabelas do modulo Cantina (docs/specs/cantina-pos-v1.md).

Seguem as regras das tabelas da Livraria (bookstore.py): entity_id em todas as linhas e em todas as ligacoes, `number`
sequencial por entidade, precos em Numeric(10, 2), custos em Numeric(12, 4) e quem fez com o id e o nome do momento.

O que muda na Cantina:
- Um menu combinado e um artigo com is_pack. Nao tem stock: vender um menu tira do stock os artigos que o compoem.
- O custo pode ser desconhecido (NULL). Zero e um custo certo: o de um artigo doado.
- Uma oferta e uma venda com kind "gift" e total zero, com motivo.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from appgenesis.models.base import Base, TimestampMixin
from appgenesis.models.bookstore import COST, HANDOVER_KINDS, MONEY, PERCENT, _entity_fk, _in, _person_fk

# gift_reason: os motivos de oferta que o ponto de venda mostra para escolher.
LIST_KINDS = ("category", "brand", "supplier", "gift_reason", "group")
# void devolve uma venda anulada ao stock; purchase_void retira uma compra anulada.
STOCK_MOVEMENT_KINDS = ("purchase", "purchase_void", "sale", "void", "adjustment", "loss", "gift")
# expense: uma compra paga com dinheiro da gaveta.
CASH_MOVEMENT_KINDS = ("reinforcement", *HANDOVER_KINDS, "refund", "expense")
SALE_KINDS = ("sale", "gift")
SALE_STATUSES = ("completed", "voided")
CASH_SESSION_STATUSES = ("open", "closed")
# reading: o servico esta a ler; failed: nao leu, mas pode preencher-se a mao; pending: por rever; done: ja e uma compra.
INVOICE_STATUSES = ("reading", "failed", "pending", "done")


def canteen_document(number: int) -> str:
    """O numero de documento, com 10 caracteres: VC (Verbo Cafe) e oito algarismos. O prefixo nunca muda."""
    return f"VC{number:08d}"


# ###################################################################################
# (1) CONFIGURACAO DA LOJA
# ###################################################################################


class CanteenSettings(TimestampMixin, Base):
    """Uma linha por entidade. Sem linha valem os valores por omissao destas colunas."""

    __tablename__ = "canteen_settings"

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True, autoincrement=False)
    discount_limit_percent: Mapped[Decimal] = mapped_column(
        PERCENT, nullable=False, default=Decimal("10"), server_default=text("10")
    )
    allow_sale_without_stock: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    # Quem vende pode registar ofertas. Quem tem Editar no Ponto de venda pode sempre.
    sellers_can_gift: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    # Margem sobre o custo com que o Catalogo sugere o preco. Vazia, nao sugere.
    target_margin_percent: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2))
    # Vazios: o nome e o logotipo da entidade.
    store_name: Mapped[Optional[str]] = mapped_column(String(80))
    logo_path: Mapped[Optional[str]] = mapped_column(String(255))
    # Quem compra pode identificar-se com o QR do ponto de venda.
    checkin_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    # Sem impressora, o comprovativo vai por email.
    receipt_printing: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    receipt_header: Mapped[Optional[str]] = mapped_column(Text)
    receipt_footer: Mapped[Optional[str]] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "discount_limit_percent >= 0 AND discount_limit_percent <= 100", name="ck_canteen_settings_discount"
        ),
        CheckConstraint(
            "target_margin_percent IS NULL OR target_margin_percent >= 0", name="ck_canteen_settings_margin"
        ),
    )


class CanteenBuyerEntity(Base):
    """Uma entidade cujas pessoas compram nesta cantina. So a entidade Owner serve outras."""

    __tablename__ = "canteen_buyer_entities"

    store_entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True, autoincrement=False)
    buyer_entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True, autoincrement=False)

    __table_args__ = (
        CheckConstraint("store_entity_id <> buyer_entity_id", name="ck_canteen_buyer_entities_other"),
    )


class CanteenList(TimestampMixin, Base):
    """Categorias, marcas, fornecedores, motivos de oferta e grupos de artigos."""

    __tablename__ = "canteen_lists"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_canteen_lists_entity_id"),
        UniqueConstraint("entity_id", "kind", "name", name="uq_canteen_lists_name"),
        CheckConstraint(_in("kind", LIST_KINDS), name="ck_canteen_lists_kind"),
    )


class CanteenPaymentMethod(TimestampMixin, Base):
    __tablename__ = "canteen_payment_methods"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    gives_change: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    is_credit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    goes_to_drawer: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_canteen_payment_methods_entity_id"),
        UniqueConstraint("entity_id", "name", name="uq_canteen_payment_methods_name"),
        CheckConstraint("NOT (is_credit AND goes_to_drawer)", name="ck_canteen_payment_methods_credit"),
    )


# ###################################################################################
# (2) CATALOGO
# ###################################################################################


class CanteenProduct(TimestampMixin, Base):
    """stock_quantity e average_cost so mudam com um movimento de stock, na mesma transacao. Num menu ficam a zero e NULL."""

    __tablename__ = "canteen_products"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category_id: Mapped[Optional[int]] = mapped_column(Integer)
    brand_id: Mapped[Optional[int]] = mapped_column(Integer)
    # Os artigos do mesmo grupo ficam num so cartao no ponto de venda: Bolo.
    group_id: Mapped[Optional[int]] = mapped_column(Integer)
    # Peso ou volume, como vem na embalagem: 25 cl, 1 kg.
    size: Mapped[Optional[str]] = mapped_column(String(40))
    # Obrigatorio num artigo. Um menu sem codigo fica NULL, nunca texto vazio (senao so um menu podia nao ter).
    barcode: Mapped[Optional[str]] = mapped_column(String(64))
    is_pack: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    # Falso numa materia-prima: compra-se e conta-se, mas nao se vende.
    is_final: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    price: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    image_path: Mapped[Optional[str]] = mapped_column(String(255))
    min_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    # Pode ficar negativo quando a entidade permite vender sem stock.
    stock_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    # NULL: custo desconhecido. Zero: um artigo doado.
    average_cost: Mapped[Optional[Decimal]] = mapped_column(COST)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_canteen_products_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_canteen_products_number"),
        UniqueConstraint("entity_id", "barcode", name="uq_canteen_products_barcode"),
        _entity_fk("category_id", "canteen_lists", "fk_canteen_products_category"),
        _entity_fk("brand_id", "canteen_lists", "fk_canteen_products_brand"),
        _entity_fk("group_id", "canteen_lists", "fk_canteen_products_group"),
        CheckConstraint("barcode IS NULL OR barcode <> ''", name="ck_canteen_products_barcode"),
        CheckConstraint("is_pack OR barcode IS NOT NULL", name="ck_canteen_products_barcode_required"),
        CheckConstraint(
            "price >= 0 AND min_stock >= 0 AND (average_cost IS NULL OR average_cost >= 0)",
            name="ck_canteen_products_values",
        ),
        CheckConstraint(
            "NOT is_pack OR (stock_quantity = 0 AND average_cost IS NULL AND min_stock = 0)",
            name="ck_canteen_products_pack",
        ),
        Index("ix_canteen_products_entity_title", "entity_id", "title"),
    )


class CanteenPackItem(Base):
    """Um artigo de um menu combinado e quantos leva. Um menu nunca entra noutro: o servico recusa."""

    __tablename__ = "canteen_pack_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    pack_id: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        UniqueConstraint("pack_id", "product_id", name="uq_canteen_pack_items_product"),
        _entity_fk("pack_id", "canteen_products", "fk_canteen_pack_items_pack", ondelete="CASCADE"),
        _entity_fk("product_id", "canteen_products", "fk_canteen_pack_items_product"),
        CheckConstraint("quantity > 0 AND pack_id <> product_id", name="ck_canteen_pack_items_quantity"),
        Index("ix_canteen_pack_items_product", "entity_id", "product_id"),
    )


# ###################################################################################
# (3) COMPRAS
# ###################################################################################


class CanteenPurchase(TimestampMixin, Base):
    """As linhas nao mudam depois de gravadas: uma compra errada anula-se, com autor e motivo."""

    __tablename__ = "canteen_purchases"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    supplier_name: Mapped[str] = mapped_column(String(160), nullable=False)
    purchased_on: Mapped[date] = mapped_column(Date, nullable=False)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(80))
    # Oferecida por alguem: entra no stock a custo zero.
    is_donation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(150), nullable=False)
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    voided_by_user_id: Mapped[Optional[int]] = mapped_column(Integer)
    voided_by_name: Mapped[Optional[str]] = mapped_column(String(150))
    void_reason: Mapped[Optional[str]] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_canteen_purchases_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_canteen_purchases_number"),
        CheckConstraint(
            "voided_at IS NULL OR (voided_by_user_id IS NOT NULL AND voided_by_name IS NOT NULL AND void_reason IS NOT NULL)",
            name="ck_canteen_purchases_voided",
        ),
        Index("ix_canteen_purchases_entity_date", "entity_id", "purchased_on"),
    )


class CanteenPurchaseLine(Base):
    """quantity e o total de unidades que entram: packages x units_per_package. total e o que se pagou pela linha."""

    __tablename__ = "canteen_purchase_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    purchase_id: Mapped[int] = mapped_column(Integer, nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    packages: Mapped[int] = mapped_column(Integer, nullable=False)
    units_per_package: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(COST, nullable=False)
    # Linha da folha AppVerboCafé de onde veio: importar outra vez nao a repete.
    import_key: Mapped[Optional[str]] = mapped_column(String(40))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_canteen_purchase_lines_entity_id"),
        UniqueConstraint("entity_id", "import_key", name="uq_canteen_purchase_lines_import_key"),
        UniqueConstraint("purchase_id", "line_number", name="uq_canteen_purchase_lines_line"),
        _entity_fk("purchase_id", "canteen_purchases", "fk_canteen_purchase_lines_purchase", ondelete="CASCADE"),
        _entity_fk("product_id", "canteen_products", "fk_canteen_purchase_lines_product"),
        CheckConstraint(
            "packages > 0 AND units_per_package > 0 AND quantity = packages * units_per_package",
            name="ck_canteen_purchase_lines_quantity",
        ),
        CheckConstraint("total >= 0 AND unit_cost >= 0", name="ck_canteen_purchase_lines_values"),
        Index("ix_canteen_purchase_lines_product", "entity_id", "product_id"),
    )


class CanteenInvoice(TimestampMixin, Base):
    """Uma fatura enviada (fotografias ou PDF). So passa a compra, e ao stock, depois de alguem a rever."""

    __tablename__ = "canteen_invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    # Conta as leituras: uma resposta atrasada de uma leitura antiga nao escreve por cima da nova.
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    read_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    error: Mapped[Optional[str]] = mapped_column(Text)
    # Quem vendeu, para as associacoes: o NIF ou, sem ele, o nome sem acentos.
    supplier_key: Mapped[Optional[str]] = mapped_column(String(160))
    # O que se leu, ja com as contas feitas. Depois de registada, o que a pessoa confirmou.
    draft: Mapped[Optional[dict]] = mapped_column(JSON)
    purchase_id: Mapped[Optional[int]] = mapped_column(Integer)
    created_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(150), nullable=False)

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_canteen_invoices_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_canteen_invoices_number"),
        UniqueConstraint("entity_id", "purchase_id", name="uq_canteen_invoices_purchase"),
        _entity_fk("purchase_id", "canteen_purchases", "fk_canteen_invoices_purchase"),
        CheckConstraint(_in("status", INVOICE_STATUSES), name="ck_canteen_invoices_status"),
        CheckConstraint("(status = 'done') = (purchase_id IS NOT NULL)", name="ck_canteen_invoices_done"),
    )


class CanteenInvoiceFile(Base):
    """As paginas de uma fatura, na base de dados: as pastas de ficheiros do site sao publicas e isto nao pode ser."""

    __tablename__ = "canteen_invoice_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    invoice_id: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    media_type: Mapped[str] = mapped_column(String(40), nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)

    __table_args__ = (
        UniqueConstraint("invoice_id", "position", name="uq_canteen_invoice_files_position"),
        _entity_fk("invoice_id", "canteen_invoices", "fk_canteen_invoice_files_invoice", ondelete="CASCADE"),
    )


class CanteenInvoiceAlias(Base):
    """Como um fornecedor chama a um artigo, e quantas unidades traz. Aprende-se ao registar uma fatura."""

    __tablename__ = "canteen_invoice_aliases"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    supplier_key: Mapped[str] = mapped_column(String(160), nullable=False)
    line_key: Mapped[str] = mapped_column(String(200), nullable=False)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    units_per_package: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        UniqueConstraint("entity_id", "supplier_key", "line_key", name="uq_canteen_invoice_aliases_line"),
        _entity_fk("product_id", "canteen_products", "fk_canteen_invoice_aliases_product", ondelete="CASCADE"),
        CheckConstraint("units_per_package > 0", name="ck_canteen_invoice_aliases_units"),
    )


# ###################################################################################
# (4) CAIXA
# ###################################################################################


class CanteenCashSession(Base):
    """Da abertura ao fecho da caixa. Uma entidade tem no maximo uma aberta."""

    __tablename__ = "canteen_cash_sessions"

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
        UniqueConstraint("entity_id", "id", name="uq_canteen_cash_sessions_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_canteen_cash_sessions_number"),
        CheckConstraint(_in("status", CASH_SESSION_STATUSES), name="ck_canteen_cash_sessions_status"),
        CheckConstraint("opening_amount >= 0", name="ck_canteen_cash_sessions_opening"),
        CheckConstraint(
            "status = 'open' OR (closed_at IS NOT NULL AND expected_amount IS NOT NULL AND counted_amount IS NOT NULL)",
            name="ck_canteen_cash_sessions_closed",
        ),
        Index(
            "uq_canteen_cash_sessions_open",
            "entity_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
            sqlite_where=text("status = 'open'"),
        ),
    )


# ###################################################################################
# (5) VENDAS
# ###################################################################################


class CanteenSale(Base):
    """Uma venda nunca se apaga: anula-se, com autor e motivo."""

    __tablename__ = "canteen_sales"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    # Criado no ecra do POS: repetir o envio encontra a mesma venda, em vez de criar outra.
    client_request_id: Mapped[str] = mapped_column(String(36), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="sale", server_default=text("'sale'"))
    # So nas ofertas: para quem foi e porque.
    gift_reason: Mapped[Optional[str]] = mapped_column(Text)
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
    # O QR com que a pessoa se identificou. Serve uma venda.
    checkin_id: Mapped[Optional[int]] = mapped_column(Integer)
    subtotal: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    discount_total: Mapped[Decimal] = mapped_column(
        MONEY, nullable=False, default=Decimal("0"), server_default=text("0")
    )
    total: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    voided_by_user_id: Mapped[Optional[int]] = mapped_column(Integer)
    voided_by_name: Mapped[Optional[str]] = mapped_column(String(150))
    void_reason: Mapped[Optional[str]] = mapped_column(Text)
    # A caixa aberta quando se anulou: e nela que a devolucao conta, mesmo que a venda seja de outra ja fechada.
    voided_cash_session_id: Mapped[Optional[int]] = mapped_column(Integer)

    @property
    def document_number(self) -> str:
        return canteen_document(self.number)

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_canteen_sales_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_canteen_sales_number"),
        UniqueConstraint("entity_id", "client_request_id", name="uq_canteen_sales_client_request"),
        _entity_fk("cash_session_id", "canteen_cash_sessions", "fk_canteen_sales_cash_session"),
        _person_fk("customer_entity_id", "customer_member_id", "fk_canteen_sales_customer"),
        UniqueConstraint("entity_id", "checkin_id", name="uq_canteen_sales_checkin"),
        _entity_fk("checkin_id", "bookstore_checkins", "fk_canteen_sales_checkin"),
        CheckConstraint("(customer_entity_id IS NULL) = (customer_member_id IS NULL)", name="ck_canteen_sales_person"),
        _entity_fk("voided_cash_session_id", "canteen_cash_sessions", "fk_canteen_sales_voided_cash_session"),
        CheckConstraint(_in("status", SALE_STATUSES), name="ck_canteen_sales_status"),
        CheckConstraint(
            "discount_total >= 0 AND total >= 0 AND total = subtotal - discount_total", name="ck_canteen_sales_totals"
        ),
        CheckConstraint(
            "status <> 'voided' OR (voided_at IS NOT NULL AND voided_by_user_id IS NOT NULL AND void_reason IS NOT NULL "
            "AND voided_cash_session_id IS NOT NULL)",
            name="ck_canteen_sales_voided",
        ),
        CheckConstraint(_in("kind", SALE_KINDS), name="ck_canteen_sales_kind"),
        CheckConstraint(
            "(kind = 'gift') = (gift_reason IS NOT NULL) AND (kind <> 'gift' OR total = 0)",
            name="ck_canteen_sales_gift",
        ),
        Index("ix_canteen_sales_entity_date", "entity_id", "sold_at"),
        Index("ix_canteen_sales_cash_session", "entity_id", "cash_session_id"),
        Index("ix_canteen_sales_voided_cash_session", "entity_id", "voided_cash_session_id"),
    )


class CanteenSaleLine(Base):
    """Titulo, preco e custo do momento da venda: mudar o catalogo nao muda o historico."""

    __tablename__ = "canteen_sale_lines"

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
    line_total: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    # NULL: o custo nao era conhecido. Num menu, a soma do custo dos artigos.
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(COST)

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_canteen_sale_lines_entity_id"),
        UniqueConstraint("sale_id", "line_number", name="uq_canteen_sale_lines_line"),
        _entity_fk("sale_id", "canteen_sales", "fk_canteen_sale_lines_sale"),
        _entity_fk("product_id", "canteen_products", "fk_canteen_sale_lines_product"),
        CheckConstraint("quantity > 0", name="ck_canteen_sale_lines_quantity"),
        CheckConstraint(
            "discount_amount >= 0 AND line_total >= 0 AND line_total = quantity * unit_price - discount_amount",
            name="ck_canteen_sale_lines_total",
        ),
        Index("ix_canteen_sale_lines_product", "entity_id", "product_id"),
    )


class CanteenSalePayment(Base):
    """Uma venda a credito recebe aqui os pagamentos seguintes, na caixa aberta nesse dia."""

    __tablename__ = "canteen_sale_payments"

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
        _entity_fk("sale_id", "canteen_sales", "fk_canteen_sale_payments_sale"),
        _entity_fk("cash_session_id", "canteen_cash_sessions", "fk_canteen_sale_payments_cash_session"),
        _entity_fk("payment_method_id", "canteen_payment_methods", "fk_canteen_sale_payments_method"),
        CheckConstraint("amount > 0 AND change_amount >= 0", name="ck_canteen_sale_payments_amount"),
        CheckConstraint(
            "tendered_amount IS NULL OR tendered_amount = amount + change_amount",
            name="ck_canteen_sale_payments_change",
        ),
        Index("ix_canteen_sale_payments_sale", "entity_id", "sale_id"),
        Index("ix_canteen_sale_payments_cash_session", "entity_id", "cash_session_id"),
    )


# ###################################################################################
# (6) MOVIMENTOS
# ###################################################################################


class CanteenCashMovement(Base):
    """Dinheiro que entra ou sai da gaveta sem ser venda. O valor e sempre positivo; o tipo da o sentido."""

    __tablename__ = "canteen_cash_movements"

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
        _entity_fk("cash_session_id", "canteen_cash_sessions", "fk_canteen_cash_movements_cash_session"),
        _entity_fk("sale_id", "canteen_sales", "fk_canteen_cash_movements_sale"),
        CheckConstraint(_in("kind", CASH_MOVEMENT_KINDS), name="ck_canteen_cash_movements_kind"),
        CheckConstraint("amount > 0", name="ck_canteen_cash_movements_amount"),
        CheckConstraint("kind <> 'refund' OR sale_id IS NOT NULL", name="ck_canteen_cash_movements_refund"),
        CheckConstraint(
            "(received_at IS NULL AND received_amount IS NULL AND received_by_user_id IS NULL "
            f"AND received_by_name IS NULL) OR ({_in('kind', HANDOVER_KINDS)} AND received_at IS NOT NULL "
            "AND received_amount IS NOT NULL AND received_amount >= 0 AND received_by_user_id IS NOT NULL "
            "AND received_by_name IS NOT NULL AND received_by_user_id <> created_by_user_id "
            "AND (received_amount = amount OR received_notes IS NOT NULL))",
            name="ck_canteen_cash_movements_received",
        ),
        Index("ix_canteen_cash_movements_cash_session", "entity_id", "cash_session_id"),
    )


class CanteenStockMovement(Base):
    """Cada entrada (positiva) ou saida (negativa). O stock de um artigo e a soma destas linhas."""

    __tablename__ = "canteen_stock_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(COST)
    purchase_line_id: Mapped[Optional[int]] = mapped_column(Integer)
    sale_line_id: Mapped[Optional[int]] = mapped_column(Integer)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(150), nullable=False)

    __table_args__ = (
        # Cada artigo de uma linha de venda sai do stock uma vez e, se for anulada, volta uma vez.
        UniqueConstraint("sale_line_id", "product_id", "kind", name="uq_canteen_stock_movements_sale_line"),
        UniqueConstraint("purchase_line_id", "kind", name="uq_canteen_stock_movements_purchase_line"),
        _entity_fk("product_id", "canteen_products", "fk_canteen_stock_movements_product"),
        _entity_fk("purchase_line_id", "canteen_purchase_lines", "fk_canteen_stock_movements_purchase_line"),
        _entity_fk("sale_line_id", "canteen_sale_lines", "fk_canteen_stock_movements_sale_line"),
        CheckConstraint(_in("kind", STOCK_MOVEMENT_KINDS), name="ck_canteen_stock_movements_kind"),
        CheckConstraint(
            "quantity <> 0 AND (kind NOT IN ('purchase', 'void') OR quantity > 0) "
            "AND (kind NOT IN ('purchase_void', 'sale', 'loss', 'gift') OR quantity < 0)",
            name="ck_canteen_stock_movements_quantity",
        ),
        CheckConstraint(
            "(kind IN ('purchase', 'purchase_void')) = (purchase_line_id IS NOT NULL) "
            "AND (kind NOT IN ('sale', 'void') OR sale_line_id IS NOT NULL) "
            # Uma oferta pode vir do ponto de venda ou de Compras e stock.
            "AND (sale_line_id IS NULL OR kind IN ('sale', 'void', 'gift'))",
            name="ck_canteen_stock_movements_origin",
        ),
        Index("ix_canteen_stock_movements_product", "entity_id", "product_id", "created_at"),
    )
