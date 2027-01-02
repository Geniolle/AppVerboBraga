"""Compras e doacoes recebidas. docs/specs/cantina-pos-v1.md

Cada linha diz quantas embalagens vieram, quantas unidades traz cada uma e quanto se pagou por todas. O custo de cada
unidade sai dessa conta. Uma doacao entra no stock a custo zero.
As linhas nao mudam depois de gravadas. Uma compra errada anula-se e regista-se outra. Nenhuma funcao faz commit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import CanteenInvoice, CanteenProduct, CanteenPurchase, CanteenPurchaseLine
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, lock_entity, parse_price
from appgenesis.modules.bookstore.purchases import MAX_LINES, today
from appgenesis.modules.bookstore.stock import MAX_QUANTITY
from appgenesis.modules.canteen.stock import (
    Actor, add_movement, lock_stocked, parse_quantity, parse_reason, refresh_average_cost, round_cost,
)


@dataclass(frozen=True)
class LineInput:
    """Uma linha do formulario, ainda em texto. units vazio vale 1: comprou-se a unidade."""

    product_number: int | None
    packages: str
    units: str = ""
    total: str = ""
    # So nas compras vindas da folha: o ID_TABLE da linha, para nao entrar duas vezes.
    import_key: str = ""
    # So nas compras vindas de uma fatura: o numero da linha no ecra e se pode entrar a zero (o "leve 3, pague 2").
    position: int = 0
    can_be_free: bool = False


@dataclass(frozen=True)
class HeaderInput:
    supplier: str = ""
    purchased_on: str = ""
    invoice_number: str = ""
    notes: str = ""
    is_donation: bool = False


# ###################################################################################
# (1) VALIDACAO
# ###################################################################################
def same_invoice(
    session: Session, entity_id: int, supplier: str, invoice: str | None, own_id: int | None = None
) -> CanteenPurchase | None:
    """A compra, nao anulada, que ja tem esta fatura deste fornecedor."""
    if not invoice:
        return None
    rows = session.scalars(
        select(CanteenPurchase).where(
            CanteenPurchase.entity_id == entity_id, CanteenPurchase.voided_at.is_(None),
            func.lower(CanteenPurchase.invoice_number) == invoice.lower(),
        )
    )
    return next(
        (row for row in rows if row.id != own_id and row.supplier_name.casefold() == supplier.casefold()), None)


def _header(session: Session, entity_id: int, data: HeaderInput, own_id: int | None = None) -> dict:
    supplier = clean_text(data.supplier, 160, "Fornecedor")
    if not supplier:
        raise CatalogError("Indique quem ofereceu." if data.is_donation else "Indique o fornecedor.")
    try:
        purchased_on = date.fromisoformat(data.purchased_on.strip())
    except ValueError:
        raise CatalogError("Indique a data da compra.") from None
    if not 2000 <= purchased_on.year or purchased_on > today():
        raise CatalogError("A data da compra não pode ser no futuro nem antes de 2000.")
    invoice = clean_text(data.invoice_number, 80, "Fatura") or None
    other = same_invoice(session, entity_id, supplier, invoice, own_id)
    if other is not None:
        raise CatalogError(f"A fatura {invoice} de {supplier} já está na compra {other.number}.")
    notes = str(data.notes or "").strip()
    if len(notes) > 2000:
        raise CatalogError("Notas: no máximo 2000 caracteres.")
    return {
        "supplier_name": supplier, "purchased_on": purchased_on, "invoice_number": invoice, "notes": notes or None,
    }


def _line_values(line: LineInput, is_donation: bool) -> dict:
    packages, units = parse_quantity(line.packages), parse_quantity(line.units.strip() or "1")
    quantity = packages * units
    if quantity > MAX_QUANTITY:
        raise CatalogError(f"o total de unidades não pode passar de {MAX_QUANTITY}.")
    if is_donation:
        if line.total.strip() and parse_price(line.total):
            raise CatalogError("uma doação não tem valor pago.")
        total = Decimal("0.00")
    else:
        total = parse_price(line.total, "o valor pago") if line.total.strip() else None
        if total is None or not (total or line.can_be_free):
            raise CatalogError("indique o valor pago. Se foi oferecido, registe uma doação.")
    return {
        "packages": packages, "units_per_package": units, "quantity": quantity, "total": total,
        "unit_cost": round_cost(total / quantity),
    }


# ###################################################################################
# (2) LEITURA
# ###################################################################################
def get_purchase(session: Session, entity_id: int, number: int) -> CanteenPurchase:
    row = session.scalar(
        select(CanteenPurchase).where(CanteenPurchase.entity_id == entity_id, CanteenPurchase.number == number)
    )
    if row is None:
        raise CatalogError("Esta compra não existe.")
    return row


def list_purchases(session: Session, entity_id: int) -> list[tuple[CanteenPurchase, int, Decimal]]:
    """Cada compra com o numero de unidades e o total, da mais recente para a mais antiga."""
    line = CanteenPurchaseLine
    return [
        tuple(row)
        for row in session.execute(
            select(CanteenPurchase, func.sum(line.quantity), func.sum(line.total))
            .join(line, line.purchase_id == CanteenPurchase.id)
            .where(CanteenPurchase.entity_id == entity_id)
            .group_by(CanteenPurchase.id)
            .order_by(CanteenPurchase.purchased_on.desc(), CanteenPurchase.number.desc())
        )
    ]


def list_lines(session: Session, purchase: CanteenPurchase) -> list[tuple[CanteenPurchaseLine, CanteenProduct]]:
    return [
        tuple(row)
        for row in session.execute(
            select(CanteenPurchaseLine, CanteenProduct)
            .join(CanteenProduct, CanteenProduct.id == CanteenPurchaseLine.product_id)
            .where(CanteenPurchaseLine.purchase_id == purchase.id)
            .order_by(CanteenPurchaseLine.line_number)
        )
    ]


# ###################################################################################
# (3) REGISTAR, CORRIGIR O CABECALHO E ANULAR
# ###################################################################################
def register_purchase(
    session: Session, entity_id: int, data: HeaderInput, lines: list[LineInput], actor: Actor
) -> CanteenPurchase:
    """Grava a compra, da entrada aos artigos e refaz o custo medio."""
    if not lines:
        raise CatalogError("Junte pelo menos um artigo à compra.")
    if len(lines) > MAX_LINES:
        raise CatalogError(f"Uma compra tem no máximo {MAX_LINES} linhas.")
    products = lock_stocked(session, entity_id, [line.product_number for line in lines])
    header = _header(session, entity_id, data)
    last = session.scalar(select(func.max(CanteenPurchase.number)).where(CanteenPurchase.entity_id == entity_id))
    purchase = CanteenPurchase(
        entity_id=entity_id, number=(last or 0) + 1, is_donation=data.is_donation,
        created_by_user_id=actor.user_id, created_by_name=actor.name, **header,
    )
    session.add(purchase)
    session.flush()
    for index, line in enumerate(lines, start=1):
        product = products[line.product_number]
        try:
            if not product.is_active:
                raise CatalogError("o artigo está inativo.")
            values = _line_values(line, data.is_donation)
        except CatalogError as error:
            raise CatalogError(f"Linha {line.position or index}, {product.title}: {error}") from error
        row = CanteenPurchaseLine(
            entity_id=entity_id, purchase_id=purchase.id, line_number=index, product_id=product.id,
            import_key=line.import_key or None, **values,
        )
        session.add(row)
        session.flush()
        add_movement(
            session, product, "purchase", row.quantity, actor, unit_cost=row.unit_cost, purchase_line_id=row.id)
    for product in products.values():
        refresh_average_cost(session, product)
    return purchase


def update_purchase(session: Session, entity_id: int, number: int, data: HeaderInput) -> CanteenPurchase:
    """Fornecedor, data, fatura e notas. As linhas e a marca de doacao nao mudam."""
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

    Devolve os artigos que ficaram com stock negativo. Acontece quando ja sairam unidades, e resolve-se com a compra
    certa: recusar aqui impedia corrigi-la, porque a mesma fatura nao se regista duas vezes.
    """
    why = parse_reason(reason)
    lock_entity(session, entity_id)
    purchase = get_purchase(session, entity_id, number)
    session.refresh(purchase)
    if purchase.voided_at is not None:
        raise CatalogError("Esta compra já está anulada.")
    lines = list_lines(session, purchase)
    products = lock_stocked(session, entity_id, [product.number for _, product in lines])
    purchase.voided_at, purchase.void_reason = datetime.now(timezone.utc), why
    purchase.voided_by_user_id, purchase.voided_by_name = actor.user_id, actor.name
    # A fatura enviada volta a ficar por rever, com o que se tinha confirmado: corrige-se e regista-se outra vez.
    invoice = session.scalar(select(CanteenInvoice).where(
        CanteenInvoice.entity_id == entity_id, CanteenInvoice.purchase_id == purchase.id))
    if invoice is not None:
        invoice.status, invoice.purchase_id = "pending", None
    for line, product in lines:
        add_movement(
            session, product, "purchase_void", -line.quantity, actor,
            unit_cost=line.unit_cost, purchase_line_id=line.id, reason=why,
        )
    for product in products.values():
        refresh_average_cost(session, product)
    return [product.title for product in products.values() if product.stock_quantity < 0]


__all__ = [
    "HeaderInput", "LineInput", "get_purchase", "list_lines", "list_purchases", "register_purchase",
    "same_invoice", "today", "update_purchase", "void_purchase",
]
