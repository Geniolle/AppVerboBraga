"""Compras a fornecedores. docs/specs/livraria-pos-v1.md

As linhas nao mudam depois de gravadas. Uma compra errada anula-se e regista-se outra.
Nenhuma funcao faz commit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import BookstoreProduct, BookstorePurchase, BookstorePurchaseLine
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, lock_entity, parse_price
from appgenesis.modules.bookstore.stock import (
    Actor, add_movement, lock_products, parse_quantity, parse_reason, refresh_average_cost, round_cost,
)

MAX_LINES = 200


@dataclass(frozen=True)
class LineInput:
    """Uma linha do formulario, ainda em texto."""

    product_number: int | None
    quantity: str
    cover_price: str
    discount: str = ""
    # So nas compras vindas da folha: o ID_TABLE da linha, para nao entrar duas vezes.
    import_key: str = ""


@dataclass(frozen=True)
class HeaderInput:
    supplier: str = ""
    purchased_on: str = ""
    invoice_number: str = ""
    notes: str = ""


# ###################################################################################
# (1) VALIDACAO
# ###################################################################################
def today() -> date:
    return datetime.now(ZoneInfo("Europe/Lisbon")).date()


def parse_discount(value: str) -> Decimal:
    clean = str(value or "").replace("%", "").strip() or "0"
    if not re.fullmatch(r"[0-9]{1,3}([.,][0-9]{1,2})?", clean) or Decimal(clean.replace(",", ".")) > 100:
        raise CatalogError("O desconto tem de ser uma percentagem de 0 a 100.")
    return Decimal(clean.replace(",", "."))


def _header(session: Session, entity_id: int, data: HeaderInput, own_id: int | None = None) -> dict:
    supplier = clean_text(data.supplier, 160, "Fornecedor")
    if not supplier:
        raise CatalogError("Indique o fornecedor.")
    try:
        purchased_on = date.fromisoformat(data.purchased_on.strip())
    except ValueError:
        raise CatalogError("Indique a data da compra.") from None
    if not 2000 <= purchased_on.year or purchased_on > today():
        raise CatalogError("A data da compra não pode ser no futuro nem antes de 2000.")
    invoice = clean_text(data.invoice_number, 80, "Fatura") or None
    if invoice:
        same = session.scalars(
            select(BookstorePurchase).where(
                BookstorePurchase.entity_id == entity_id,
                BookstorePurchase.voided_at.is_(None),
                func.lower(BookstorePurchase.invoice_number) == invoice.lower(),
            )
        )
        for other in same:
            if other.id != own_id and other.supplier_name.casefold() == supplier.casefold():
                raise CatalogError(f"A fatura {invoice} de {supplier} já está na compra {other.number}.")
    notes = str(data.notes or "").strip()
    if len(notes) > 2000:
        raise CatalogError("Notas: no máximo 2000 caracteres.")
    return {
        "supplier_name": supplier, "purchased_on": purchased_on, "invoice_number": invoice, "notes": notes or None,
    }


# ###################################################################################
# (2) LEITURA
# ###################################################################################
def get_purchase(session: Session, entity_id: int, number: int) -> BookstorePurchase:
    row = session.scalar(
        select(BookstorePurchase).where(BookstorePurchase.entity_id == entity_id, BookstorePurchase.number == number)
    )
    if row is None:
        raise CatalogError("Esta compra não existe.")
    return row


def list_purchases(session: Session, entity_id: int) -> list[tuple[BookstorePurchase, int, Decimal]]:
    """Cada compra com o numero de exemplares e o total, da mais recente para a mais antiga."""
    line = BookstorePurchaseLine
    return [
        tuple(row)
        for row in session.execute(
            select(BookstorePurchase, func.sum(line.quantity), func.sum(line.quantity * line.unit_cost))
            .join(line, line.purchase_id == BookstorePurchase.id)
            .where(BookstorePurchase.entity_id == entity_id)
            .group_by(BookstorePurchase.id)
            .order_by(BookstorePurchase.purchased_on.desc(), BookstorePurchase.number.desc())
        )
    ]


def list_lines(session: Session, purchase: BookstorePurchase) -> list[tuple[BookstorePurchaseLine, BookstoreProduct]]:
    return [
        tuple(row)
        for row in session.execute(
            select(BookstorePurchaseLine, BookstoreProduct)
            .join(BookstoreProduct, BookstoreProduct.id == BookstorePurchaseLine.product_id)
            .where(BookstorePurchaseLine.purchase_id == purchase.id)
            .order_by(BookstorePurchaseLine.line_number)
        )
    ]


# ###################################################################################
# (3) REGISTAR, CORRIGIR O CABECALHO E ANULAR
# ###################################################################################
def register_purchase(
    session: Session, entity_id: int, data: HeaderInput, lines: list[LineInput], actor: Actor
) -> BookstorePurchase:
    """Grava a compra, da entrada aos livros e refaz o custo medio."""
    if not lines:
        raise CatalogError("Junte pelo menos um livro à compra.")
    if len(lines) > MAX_LINES:
        raise CatalogError(f"Uma compra tem no máximo {MAX_LINES} linhas.")
    products = lock_products(session, entity_id, [line.product_number for line in lines])
    header = _header(session, entity_id, data)
    last = session.scalar(select(func.max(BookstorePurchase.number)).where(BookstorePurchase.entity_id == entity_id))
    purchase = BookstorePurchase(
        entity_id=entity_id, number=(last or 0) + 1, created_by_user_id=actor.user_id, created_by_name=actor.name,
        **header,
    )
    session.add(purchase)
    session.flush()
    for position, line in enumerate(lines, start=1):
        product = products[line.product_number]
        try:
            if not product.is_active:
                raise CatalogError("o livro está inativo.")
            quantity = parse_quantity(line.quantity)
            cover_price = parse_price(line.cover_price, "o preço de capa")
            discount = parse_discount(line.discount)
        except CatalogError as error:
            raise CatalogError(f"Linha {position}, {product.title}: {error}") from error
        row = BookstorePurchaseLine(
            entity_id=entity_id, purchase_id=purchase.id, line_number=position, product_id=product.id,
            quantity=quantity, cover_price=cover_price, discount_percent=discount,
            unit_cost=round_cost(cover_price * (100 - discount) / 100), import_key=line.import_key or None,
        )
        session.add(row)
        session.flush()
        add_movement(
            session, product, "purchase", quantity, actor, unit_cost=row.unit_cost, purchase_line_id=row.id)
    for product in products.values():
        refresh_average_cost(session, product)
    return purchase


def update_purchase(session: Session, entity_id: int, number: int, data: HeaderInput) -> BookstorePurchase:
    """Fornecedor, data, fatura e notas. As linhas nao mudam."""
    lock_entity(session, entity_id)
    purchase = get_purchase(session, entity_id, number)
    if purchase.voided_at is not None:
        raise CatalogError("Esta compra está anulada.")
    for column, value in _header(session, entity_id, data, purchase.id).items():
        setattr(purchase, column, value)
    session.flush()
    return purchase


def void_purchase(session: Session, entity_id: int, number: int, reason: str, actor: Actor) -> list[str]:
    """Retira do stock o que a compra trouxe. A compra fica no historico, com autor e motivo.

    Devolve os livros que ficaram com stock negativo. Acontece quando ja sairam exemplares, e resolve-se
    com a compra certa: recusar aqui impedia corrigi-la, porque a mesma fatura nao se regista duas vezes.
    """
    why = parse_reason(reason)
    lock_entity(session, entity_id)
    purchase = get_purchase(session, entity_id, number)
    session.refresh(purchase)
    if purchase.voided_at is not None:
        raise CatalogError("Esta compra já está anulada.")
    lines = list_lines(session, purchase)
    products = lock_products(session, entity_id, [product.number for _, product in lines])
    purchase.voided_at, purchase.void_reason = datetime.now(timezone.utc), why
    purchase.voided_by_user_id, purchase.voided_by_name = actor.user_id, actor.name
    for line, product in lines:
        add_movement(
            session, product, "purchase_void", -line.quantity, actor,
            unit_cost=line.unit_cost, purchase_line_id=line.id, reason=why,
        )
    for product in products.values():
        refresh_average_cost(session, product)
    return [product.title for product in products.values() if product.stock_quantity < 0]


__all__ = [
    "HeaderInput", "LineInput", "get_purchase", "list_lines", "list_purchases", "parse_discount",
    "register_purchase", "today", "update_purchase", "void_purchase",
]
