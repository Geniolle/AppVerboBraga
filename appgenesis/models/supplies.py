"""Tabelas do modulo Mercadorias (docs/specs/mercadorias-v1.md): cabazes e material de uso ou consumo.

Seguem as regras das tabelas da Livraria (bookstore.py): entity_id em todas as linhas e em todas as ligacoes, `number`
sequencial por entidade e quem fez com o id e o nome do momento.

Uma entrada, uma saida ou um inventario e um documento, com uma linha de movimento por artigo. Nada se edita nem se
apaga: anular junta ao documento as linhas contrarias, com kind "void".
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from appgenesis.models.base import Base, TimestampMixin
from appgenesis.models.bookstore import MONEY, _entity_fk, _in

# exit_reason: os motivos de saida que o ecra Movimentos mostra para escolher.
SUPPLIES_LIST_KINDS = ("category", "exit_reason")
SUPPLIES_DOCUMENT_KINDS = ("entry", "exit", "count")
SUPPLIES_MOVEMENT_KINDS = (*SUPPLIES_DOCUMENT_KINDS, "void")
SUPPLIES_ORIGINS = ("purchase", "donation")


# ###################################################################################
# (1) CONFIGURACAO
# ###################################################################################


class SuppliesSettings(TimestampMixin, Base):
    """Uma linha por entidade."""

    __tablename__ = "supplies_settings"

    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), primary_key=True, autoincrement=False)
    # Quantos dias antes da validade comeca o aviso.
    expiry_warning_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default=text("30"))
    # Com que comeca um registo no Scanner. Sem ligacao as tabelas: um valor que deixou de existir conta como vazio.
    scan_origin: Mapped[str] = mapped_column(
        String(20), nullable=False, default="donation", server_default=text("'donation'"))
    scan_reason_id: Mapped[Optional[int]] = mapped_column(Integer)
    scan_department_id: Mapped[Optional[int]] = mapped_column(Integer)

    __table_args__ = (
        CheckConstraint("expiry_warning_days >= 0", name="ck_supplies_settings_expiry"),
        CheckConstraint(_in("scan_origin", SUPPLIES_ORIGINS), name="ck_supplies_settings_scan_origin"),
    )


class SuppliesList(TimestampMixin, Base):
    """Categorias e motivos de saida, editaveis em Produtos."""

    __tablename__ = "supplies_lists"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_supplies_lists_entity_id"),
        UniqueConstraint("entity_id", "kind", "name", name="uq_supplies_lists_name"),
        CheckConstraint(_in("kind", SUPPLIES_LIST_KINDS), name="ck_supplies_lists_kind"),
    )


# ###################################################################################
# (2) PRODUTOS
# ###################################################################################


class SuppliesProduct(TimestampMixin, Base):
    __tablename__ = "supplies_products"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    # O nome sem maiusculas, acentos nem espacos a mais: «Cafe» e «Café» sao o mesmo produto.
    name_key: Mapped[str] = mapped_column(String(255), nullable=False)
    category_id: Mapped[int] = mapped_column(Integer, nullable=False)
    image_path: Mapped[Optional[str]] = mapped_column(String(255))
    # Zero: sem aviso de stock baixo.
    min_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    # A soma dos movimentos. So muda com um movimento, na mesma transacao.
    stock_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_supplies_products_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_supplies_products_number"),
        UniqueConstraint("entity_id", "name_key", name="uq_supplies_products_name_key"),
        _entity_fk("category_id", "supplies_lists", "fk_supplies_products_category"),
        CheckConstraint("name_key <> ''", name="ck_supplies_products_name_key"),
        CheckConstraint("min_stock >= 0 AND stock_quantity >= 0", name="ck_supplies_products_stock"),
        CheckConstraint("is_active OR stock_quantity = 0", name="ck_supplies_products_inactive"),
    )


# ###################################################################################
# (3) MOVIMENTOS
# ###################################################################################


class SuppliesDocument(TimestampMixin, Base):
    """Uma entrada, uma saida ou um inventario."""

    __tablename__ = "supplies_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    # Vem do formulario: o mesmo pedido enviado duas vezes nao grava duas vezes.
    request_key: Mapped[str] = mapped_column(String(64), nullable=False)
    # So nas entradas.
    origin: Mapped[Optional[str]] = mapped_column(String(20))
    supplier_name: Mapped[Optional[str]] = mapped_column(String(160))
    total: Mapped[Optional[Decimal]] = mapped_column(MONEY)
    # So nas saidas.
    reason_id: Mapped[Optional[int]] = mapped_column(Integer)
    department_id: Mapped[Optional[int]] = mapped_column(Integer)
    # Num inventario e o motivo do acerto, e e obrigatorio.
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(150), nullable=False)
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    voided_by_user_id: Mapped[Optional[int]] = mapped_column(Integer)
    voided_by_name: Mapped[Optional[str]] = mapped_column(String(150))
    void_reason: Mapped[Optional[str]] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("entity_id", "id", name="uq_supplies_documents_entity_id"),
        UniqueConstraint("entity_id", "number", name="uq_supplies_documents_number"),
        UniqueConstraint("entity_id", "request_key", name="uq_supplies_documents_request_key"),
        _entity_fk("reason_id", "supplies_lists", "fk_supplies_documents_reason"),
        _entity_fk("department_id", "departments", "fk_supplies_documents_department"),
        CheckConstraint(_in("kind", SUPPLIES_DOCUMENT_KINDS), name="ck_supplies_documents_kind"),
        CheckConstraint(
            f"(kind = 'entry') = (origin IS NOT NULL) AND (origin IS NULL OR {_in('origin', SUPPLIES_ORIGINS)})",
            name="ck_supplies_documents_origin",
        ),
        # Uma doacao nao tem valor; fora das entradas nao ha fornecedor nem valor.
        CheckConstraint(
            "(total IS NULL OR (total >= 0 AND origin IS NOT NULL AND origin = 'purchase')) "
            "AND (supplier_name IS NULL OR kind = 'entry')",
            name="ck_supplies_documents_purchase",
        ),
        CheckConstraint(
            "(kind = 'exit') = (reason_id IS NOT NULL) AND (kind = 'exit') = (department_id IS NOT NULL)",
            name="ck_supplies_documents_exit",
        ),
        CheckConstraint("kind <> 'count' OR notes IS NOT NULL", name="ck_supplies_documents_count"),
        CheckConstraint(
            "voided_at IS NULL OR (voided_by_user_id IS NOT NULL AND voided_by_name IS NOT NULL AND void_reason IS NOT NULL)",
            name="ck_supplies_documents_voided",
        ),
        Index("ix_supplies_documents_entity_date", "entity_id", "occurred_on"),
        Index("ix_supplies_documents_department", "entity_id", "department_id"),
    )


class SuppliesMovement(Base):
    """Cada entrada (positiva) ou saida (negativa). O stock de um produto e a soma destas linhas."""

    __tablename__ = "supplies_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"), nullable=False)
    document_id: Mapped[int] = mapped_column(Integer, nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    # So nas entradas. O mesmo produto pode entrar em duas linhas, com validades diferentes.
    expires_on: Mapped[Optional[date]] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        # Cada linha mexe no stock uma vez e, se o documento for anulado, volta uma vez.
        UniqueConstraint("document_id", "line_number", "kind", name="uq_supplies_movements_line"),
        _entity_fk("document_id", "supplies_documents", "fk_supplies_movements_document"),
        _entity_fk("product_id", "supplies_products", "fk_supplies_movements_product"),
        CheckConstraint(_in("kind", SUPPLIES_MOVEMENT_KINDS), name="ck_supplies_movements_kind"),
        CheckConstraint(
            "quantity <> 0 AND (kind <> 'entry' OR quantity > 0) AND (kind <> 'exit' OR quantity < 0)",
            name="ck_supplies_movements_quantity",
        ),
        CheckConstraint("expires_on IS NULL OR kind = 'entry'", name="ck_supplies_movements_expiry"),
        Index("ix_supplies_movements_product", "entity_id", "product_id", "created_at"),
    )
