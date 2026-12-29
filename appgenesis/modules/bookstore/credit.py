"""Dividas das vendas a credito. docs/specs/livraria-pos-v1.md

Receber acrescenta um pagamento a venda original, na caixa aberta nesse momento. Nenhuma funcao faz commit.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from appgenesis.models import BookstoreSale, BookstoreSalePayment
from appgenesis.modules.bookstore.buyers import Buyer
from appgenesis.modules.bookstore.cash import is_stale, lock_open_cash
from appgenesis.modules.bookstore.catalog import CatalogError, sort_key
from appgenesis.modules.bookstore.customers import FoundCustomer, buyer_key, customer_key, search_customers
from appgenesis.modules.bookstore.points import earn_points
from appgenesis.modules.bookstore.sales import (
    ZERO, PaymentInput, SaleDetail, add_payment, check_payments, get_sale, sale_details,
)
from appgenesis.modules.bookstore.stock import Actor


@dataclass(frozen=True)
class Debt:
    """Uma venda por pagar. customer_due e tudo o que a mesma pessoa deve."""

    detail: SaleDetail
    customer_due: Decimal


# ###################################################################################
# (1) LEITURA
# ###################################################################################
def _open_sales(session: Session, entity_id: int) -> list[SaleDetail]:
    sale, payment = BookstoreSale, BookstoreSalePayment
    paid = func.sum(case((payment.is_credit.is_(True), 0), else_=payment.amount))
    ids = (
        select(sale.id).join(payment, payment.sale_id == sale.id)
        .where(sale.entity_id == entity_id, sale.status == "completed")
        .group_by(sale.id, sale.total).having(sale.total > paid)
    )
    rows = session.scalars(select(sale).where(sale.id.in_(ids)).order_by(sale.number)).all()
    # O valor certo e o da venda, em Decimal: a consulta so evita ler as que ja estao pagas.
    return [detail for detail in sale_details(session, rows) if detail.due > 0]


def _due_by_customer(details: list[SaleDetail]) -> dict[tuple[str, str], Decimal]:
    totals: dict[tuple[str, str], Decimal] = defaultdict(lambda: ZERO)
    for detail in details:
        totals[customer_key(detail.sale)] += detail.due
    return totals


def list_debts(session: Session, entity_id: int) -> list[Debt]:
    """Por pessoa, de A a Z, e em cada pessoa a venda mais antiga primeiro."""
    details = _open_sales(session, entity_id)
    totals = _due_by_customer(details)
    rows = [Debt(detail, totals[customer_key(detail.sale)]) for detail in details]
    return sorted(rows, key=lambda row: (
        sort_key(row.detail.customer_name), customer_key(row.detail.sale), row.detail.sale.number))


def find_customers(session: Session, entity_id: int, text: str) -> list[tuple[FoundCustomer, Decimal]]:
    """Os clientes encontrados e quanto cada um ja deve."""
    found = search_customers(session, entity_id, text)
    totals = _due_by_customer(_open_sales(session, entity_id)) if found else {}
    return [(row, totals.get(row.key, ZERO)) for row in found]


def buyer_due(session: Session, entity_id: int, buyer: Buyer) -> Decimal:
    """Quanto uma pessoa dos Contactos ja deve."""
    return _due_by_customer(_open_sales(session, entity_id)).get(buyer_key(buyer), ZERO)


# ###################################################################################
# (2) RECEBER
# ###################################################################################
def receive_debt(
    session: Session, entity_id: int, number: int, payment: PaymentInput, seen_due: Decimal, actor: Actor
) -> BookstoreSale:
    """seen_due e a divida que a pessoa via: repetir o pedido e recusado, porque a divida ja desceu."""
    cash = lock_open_cash(session, entity_id)
    if is_stale(cash):
        raise CatalogError("A caixa ficou aberta de outro dia. Feche-a antes de receber.")
    sale = get_sale(session, entity_id, number)
    if sale.status == "voided":
        raise CatalogError(f"A venda {sale.document_number} foi anulada por {sale.voided_by_name}. Já não há dívida.")
    due = sale_details(session, [sale])[0].due
    if due <= 0:
        raise CatalogError(f"A venda {sale.document_number} já está paga.")
    if due != seen_due:
        raise CatalogError(f"A dívida da venda {sale.document_number} mudou. Confirme o que falta pagar.")
    if not ZERO < payment.amount <= due:
        raise CatalogError("O valor não pode passar da dívida.")
    [(_, method)] = check_payments(session, entity_id, [payment], payment.amount)
    if method.is_credit:
        raise CatalogError("Uma dívida não se paga a crédito. Escolha outra forma de pagamento.")
    add_payment(session, sale, cash, payment, method, actor)
    if payment.amount == due:
        earn_points(session, sale)
    return sale


__all__ = ["Debt", "buyer_due", "find_customers", "list_debts", "receive_debt"]
