"""Vendas da Livraria. docs/specs/livraria-pos-v1.md

Uma venda e uma so transacao: livros bloqueados, stock e preco confirmados, venda, pagamento e movimentos.
Nenhuma funcao faz commit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import (
    BookstoreCashSession, BookstorePaymentMethod, BookstoreProduct, BookstoreSale, BookstoreSaleLine,
    BookstoreSalePayment, BookstoreSettings,
)
from appgenesis.modules.bookstore.cash import MAX_AMOUNT, is_stale, lock_open_cash
from appgenesis.modules.bookstore.catalog import CatalogError, lock_entity
from appgenesis.modules.bookstore.stock import Actor, add_movement, lock_products

BEST_SELLERS_DAYS = 180


@dataclass(frozen=True)
class SaleLineInput:
    """price e o preco que a pessoa via no ecra."""

    product_number: int
    quantity: int
    price: Decimal


# ###################################################################################
# (1) LEITURA
# ###################################################################################
def allows_sale_without_stock(session: Session, entity_id: int) -> bool:
    return bool(session.scalar(
        select(BookstoreSettings.allow_sale_without_stock).where(BookstoreSettings.entity_id == entity_id)
    ))


def sold_quantities(session: Session, entity_id: int) -> dict[int, int]:
    """Exemplares vendidos ha pouco, por id do livro: a ordem de Mais vendidos."""
    since = datetime.now(timezone.utc) - timedelta(days=BEST_SELLERS_DAYS)
    return {product_id: quantity for product_id, quantity in session.execute(
        select(BookstoreSaleLine.product_id, func.sum(BookstoreSaleLine.quantity))
        .join(BookstoreSale, BookstoreSale.id == BookstoreSaleLine.sale_id)
        .where(BookstoreSale.entity_id == entity_id, BookstoreSale.status == "completed", BookstoreSale.sold_at >= since)
        .group_by(BookstoreSaleLine.product_id)
    )}


def sale_payment(session: Session, sale: BookstoreSale) -> BookstoreSalePayment:
    return session.scalars(
        select(BookstoreSalePayment).where(BookstoreSalePayment.sale_id == sale.id).order_by(BookstoreSalePayment.id)
    ).first()


def sale_books(session: Session, sale: BookstoreSale) -> int:
    return session.scalar(select(func.sum(BookstoreSaleLine.quantity)).where(BookstoreSaleLine.sale_id == sale.id))


def list_sales(session: Session, cash: BookstoreCashSession) -> list[tuple[BookstoreSale, str, str]]:
    """As vendas de uma caixa: (venda, livros, formas de pagamento)."""
    titles: dict[int, list[str]] = {}
    for line in session.scalars(
        select(BookstoreSaleLine).join(BookstoreSale, BookstoreSale.id == BookstoreSaleLine.sale_id)
        .where(BookstoreSale.entity_id == cash.entity_id, BookstoreSale.cash_session_id == cash.id)
        .order_by(BookstoreSaleLine.sale_id, BookstoreSaleLine.line_number)
    ):
        titles.setdefault(line.sale_id, []).append(f"{line.quantity} × {line.title}")
    methods: dict[int, list[str]] = {}
    for payment in session.scalars(
        select(BookstoreSalePayment).join(BookstoreSale, BookstoreSale.id == BookstoreSalePayment.sale_id)
        .where(BookstoreSale.entity_id == cash.entity_id, BookstoreSale.cash_session_id == cash.id)
        .order_by(BookstoreSalePayment.id)
    ):
        methods.setdefault(payment.sale_id, []).append(payment.method_name)
    return [
        (sale, ", ".join(titles.get(sale.id, [])), ", ".join(methods.get(sale.id, [])))
        for sale in session.scalars(
            select(BookstoreSale)
            .where(BookstoreSale.entity_id == cash.entity_id, BookstoreSale.cash_session_id == cash.id)
            .order_by(BookstoreSale.number.desc())
        )
    ]


# ###################################################################################
# (2) VENDER
# ###################################################################################
def _payment_method(session: Session, entity_id: int, method_id: int) -> BookstorePaymentMethod:
    method = session.scalar(select(BookstorePaymentMethod).where(
        BookstorePaymentMethod.entity_id == entity_id, BookstorePaymentMethod.id == method_id,
        BookstorePaymentMethod.is_active.is_(True), BookstorePaymentMethod.is_credit.is_(False),
    ))
    if method is None:
        raise CatalogError("Escolha outra forma de pagamento.")
    return method


def _same_request(
    session: Session, sale: BookstoreSale, lines: list[SaleLineInput], method_id: int, tendered: Decimal | None
) -> bool:
    """O mesmo identificador com outro conteudo nao e uma repeticao: responder com sucesso perdia livros."""
    recorded = {
        number: (quantity, price)
        for number, quantity, price in session.execute(
            select(BookstoreProduct.number, BookstoreSaleLine.quantity, BookstoreSaleLine.unit_price)
            .join(BookstoreProduct, BookstoreProduct.id == BookstoreSaleLine.product_id)
            .where(BookstoreSaleLine.sale_id == sale.id)
        )
    }
    payment = sale_payment(session, sale)
    return (
        recorded == {line.product_number: (line.quantity, line.price) for line in lines}
        and payment.payment_method_id == method_id
        and (payment.tendered_amount is None or payment.tendered_amount == tendered)
    )


def register_sale(
    session: Session, entity_id: int, request_id: str, lines: list[SaleLineInput], method_id: int,
    tendered: Decimal | None, actor: Actor,
) -> BookstoreSale:
    """Regista a venda. Repetir o mesmo pedido devolve a que ja existe, sem vender outra vez."""
    lock_entity(session, entity_id)
    existing = session.scalar(select(BookstoreSale).where(
        BookstoreSale.entity_id == entity_id, BookstoreSale.client_request_id == request_id
    ))
    if existing is not None:
        if not _same_request(session, existing, lines, method_id, tendered):
            raise CatalogError(f"Este pagamento já ficou registado na venda {existing.number}, com outros livros.")
        return existing
    cash = lock_open_cash(session, entity_id)
    if is_stale(cash):
        raise CatalogError("A caixa ficou aberta de outro dia. Feche-a antes de vender.")
    if not lines:
        raise CatalogError("Junte pelo menos um livro.")
    if len({line.product_number for line in lines}) != len(lines):
        raise CatalogError("O mesmo livro aparece duas vezes na venda.")
    products = lock_products(session, entity_id, [line.product_number for line in lines])
    without_stock = allows_sale_without_stock(session, entity_id)
    for line in lines:
        product = products[line.product_number]
        if not product.is_active or product.price <= 0:
            raise CatalogError(f"{product.title} já não está à venda.")
        if product.price != line.price:
            raise CatalogError(f"O preço de {product.title} mudou. Confirme o novo total.")
        if line.quantity < 1 or (line.quantity > product.stock_quantity and not without_stock):
            raise CatalogError(f"{product.title}: só há {max(product.stock_quantity, 0)} em stock.")

    total = sum((products[line.product_number].price * line.quantity for line in lines), Decimal("0"))
    method = _payment_method(session, entity_id, method_id)
    change = Decimal("0")
    if method.gives_change:
        if tendered is None or not total <= tendered <= MAX_AMOUNT:
            raise CatalogError("O valor recebido não chega para pagar a venda.")
        change = tendered - total
    last = session.scalar(select(func.max(BookstoreSale.number)).where(BookstoreSale.entity_id == entity_id))
    sale = BookstoreSale(
        entity_id=entity_id, number=(last or 0) + 1, client_request_id=request_id, cash_session_id=cash.id,
        seller_user_id=actor.user_id, seller_name=actor.name, subtotal=total, total=total,
    )
    session.add(sale)
    session.flush()
    for position, line in enumerate(lines, start=1):
        product = products[line.product_number]
        row = BookstoreSaleLine(
            entity_id=entity_id, sale_id=sale.id, line_number=position, product_id=product.id, title=product.title,
            quantity=line.quantity, unit_price=product.price, line_total=product.price * line.quantity,
            unit_cost=product.average_cost,
        )
        session.add(row)
        session.flush()
        add_movement(session, product, "sale", -line.quantity, actor, sale_line_id=row.id)
    session.add(BookstoreSalePayment(
        entity_id=entity_id, sale_id=sale.id, cash_session_id=cash.id, payment_method_id=method.id,
        method_name=method.name, is_credit=False, goes_to_drawer=method.goes_to_drawer, amount=total,
        tendered_amount=tendered if method.gives_change else None, change_amount=change,
        received_by_user_id=actor.user_id, received_by_name=actor.name,
    ))
    session.flush()
    return sale


__all__ = [
    "SaleLineInput", "allows_sale_without_stock", "list_sales", "register_sale", "sale_books", "sale_payment",
    "sold_quantities",
]
