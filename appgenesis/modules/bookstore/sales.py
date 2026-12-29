"""Vendas da Livraria. docs/specs/livraria-pos-v1.md

Uma venda e uma so transacao: livros bloqueados, stock e preco confirmados, venda, pagamentos e movimentos.
Anular e outra: os livros voltam ao stock e o dinheiro sai da caixa aberta nesse momento.
Uma venda a credito guarda o que ficou por pagar numa linha de pagamento a credito. O que se recebe depois entra em
credit.py. Nenhuma funcao faz commit.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import (
    BookstoreCashMovement, BookstoreCashSession, BookstorePaymentMethod, BookstoreProduct, BookstoreSale,
    BookstoreSaleLine, BookstoreSalePayment,
)
from appgenesis.modules.bookstore.campaigns import best_discount, current_campaigns, points_factor
from appgenesis.modules.bookstore.cash import MAX_AMOUNT, cash_totals, is_stale, lock_open_cash
from appgenesis.modules.bookstore.catalog import CatalogError, lock_entity
from appgenesis.modules.bookstore.customers import CustomerInput, check_customer, customer_fields, customer_names
from appgenesis.modules.bookstore.points import (
    checkin_buyer, earn_points, points_for, undo_points, use_checkin, use_voucher, voucher_shares,
)
from appgenesis.modules.bookstore.settings import allows_sale_without_stock, discount_limit
from appgenesis.modules.bookstore.stock import Actor, add_movement, lock_products, parse_reason

BEST_SELLERS_DAYS = 180
MAX_PAYMENTS = 2
RECENT_SALES = 50
CENT = Decimal("0.01")
ZERO = Decimal("0")


@dataclass(frozen=True)
class SaleLineInput:
    """price e o preco que a pessoa via no ecra. percent e o desconto dado por quem vende, de 0 a 100.

    campaign e a percentagem da campanha que o ecra mostrava. As duas nunca se somam: vale a maior.
    """

    product_number: int
    quantity: int
    price: Decimal
    percent: Decimal = ZERO
    campaign: Decimal = ZERO

    @property
    def discount(self) -> Decimal:
        return discount_amount(self.price, self.quantity, max(self.percent, self.campaign))


@dataclass(frozen=True)
class PaymentInput:
    """amount paga a venda. tendered e o que a pessoa entregou, nas formas de pagamento que dao troco."""

    method_id: int
    amount: Decimal
    tendered: Decimal | None = None


@dataclass
class SaleDetail:
    """Uma venda com os livros e os pagamentos, pela ordem em que foram feitos."""

    sale: BookstoreSale
    lines: list[BookstoreSaleLine] = field(default_factory=list)
    payments: list[BookstoreSalePayment] = field(default_factory=list)
    customer_name: str = ""

    @property
    def original(self) -> list[BookstoreSalePayment]:
        """Os pagamentos feitos na venda. O credito e sempre o ultimo: os que vem depois sao dividas recebidas."""
        for position, row in enumerate(self.payments, start=1):
            if row.is_credit:
                return self.payments[:position]
        return self.payments

    @property
    def later(self) -> list[BookstoreSalePayment]:
        return self.payments[len(self.original):]

    @property
    def paid(self) -> Decimal:
        return sum((row.amount for row in self.payments if not row.is_credit), ZERO)

    @property
    def due(self) -> Decimal:
        """O que falta pagar. Uma venda anulada nao deve nada."""
        return ZERO if self.sale.status == "voided" else self.sale.total - self.paid

    @property
    def voucher(self) -> Decimal:
        """A parte do desconto que veio de um voucher."""
        return sum((line.voucher_amount for line in self.lines), ZERO)

    @property
    def campaigns(self) -> list[str]:
        return list(dict.fromkeys(line.campaign_name for line in self.lines if line.campaign_name))

    @property
    def drawer(self) -> Decimal:
        """O que se devolve em dinheiro se a venda for anulada."""
        return sum((row.amount for row in self.payments if row.goes_to_drawer), ZERO)


def discount_amount(price: Decimal, quantity: int, percent: Decimal) -> Decimal:
    """Arredondado por linha, com meio centimo para cima. O ecra faz a mesma conta em pos_rules_v1.js."""
    return (price * quantity * percent / 100).quantize(CENT, ROUND_HALF_UP)


# ###################################################################################
# (1) LEITURA
# ###################################################################################
def sold_quantities(session: Session, entity_id: int) -> dict[int, int]:
    """Exemplares vendidos ha pouco, por id do livro: a ordem de Mais vendidos."""
    since = datetime.now(timezone.utc) - timedelta(days=BEST_SELLERS_DAYS)
    return {product_id: quantity for product_id, quantity in session.execute(
        select(BookstoreSaleLine.product_id, func.sum(BookstoreSaleLine.quantity))
        .join(BookstoreSale, BookstoreSale.id == BookstoreSaleLine.sale_id)
        .where(BookstoreSale.entity_id == entity_id, BookstoreSale.status == "completed", BookstoreSale.sold_at >= since)
        .group_by(BookstoreSaleLine.product_id)
    )}


def sale_details(session: Session, sales: Sequence[BookstoreSale]) -> list[SaleDetail]:
    names = customer_names(session, sales)
    details = {sale.id: SaleDetail(sale, customer_name=names.get(sale.id, "")) for sale in sales}
    for line in session.scalars(
        select(BookstoreSaleLine).where(BookstoreSaleLine.sale_id.in_(details)).order_by(BookstoreSaleLine.line_number)
    ):
        details[line.sale_id].lines.append(line)
    for payment in session.scalars(
        select(BookstoreSalePayment).where(BookstoreSalePayment.sale_id.in_(details)).order_by(BookstoreSalePayment.id)
    ):
        details[payment.sale_id].payments.append(payment)
    return list(details.values())


def sale_detail(session: Session, sale: BookstoreSale) -> SaleDetail:
    return sale_details(session, [sale])[0]


def get_sale(session: Session, entity_id: int, number: int) -> BookstoreSale:
    """Com a entidade ja bloqueada: le o que ficou gravado, e nao uma copia anterior."""
    sale = session.scalar(
        select(BookstoreSale).where(BookstoreSale.entity_id == entity_id, BookstoreSale.number == number)
        .execution_options(populate_existing=True)
    )
    if sale is None:
        raise CatalogError("Esta venda não existe.")
    return sale


def list_sales(session: Session, cash: BookstoreCashSession) -> list[SaleDetail]:
    """As vendas de uma caixa, a mais recente primeiro."""
    return sale_details(session, session.scalars(
        select(BookstoreSale)
        .where(BookstoreSale.entity_id == cash.entity_id, BookstoreSale.cash_session_id == cash.id)
        .order_by(BookstoreSale.number.desc())
    ).all())


def find_sales(session: Session, entity_id: int, number: int | None = None) -> list[SaleDetail]:
    """As ultimas vendas da entidade, ou so a que tem este numero."""
    query = select(BookstoreSale).where(BookstoreSale.entity_id == entity_id)
    if number is not None:
        query = query.where(BookstoreSale.number == number)
    return sale_details(session, session.scalars(query.order_by(BookstoreSale.number.desc()).limit(RECENT_SALES)).all())


# ###################################################################################
# (2) VENDER
# ###################################################################################
def _same_request(
    session: Session, sale: BookstoreSale, lines: Sequence[SaleLineInput], payments: Sequence[PaymentInput],
    customer: CustomerInput | None, checkin_id: int | None, voucher_id: int | None,
) -> bool:
    """O mesmo identificador com outro conteudo nao e uma repeticao: responder com sucesso perdia livros."""
    detail = sale_detail(session, sale)
    numbers = dict(session.execute(
        select(BookstoreProduct.id, BookstoreProduct.number)
        .where(BookstoreProduct.id.in_([line.product_id for line in detail.lines]))
    ).all())
    return (
        {numbers[row.product_id]: (row.quantity, row.unit_price, row.discount_amount - row.voucher_amount)
         for row in detail.lines}
        == {row.product_number: (row.quantity, row.price, row.discount)
            for row in lines}
        and {row.payment_method_id: (row.amount, row.tendered_amount) for row in detail.original}
        == {row.method_id: (row.amount, row.tendered) for row in payments}
        and (sale.checkin_id, sale.voucher_id) == (checkin_id, voucher_id)
        # Com check-in, o cliente e quem o fez: nao vem no pedido.
        and (checkin_id is not None
             or (sale.customer_entity_id, sale.customer_member_id, sale.customer_name, sale.customer_phone)
             == customer_fields(customer))
    )


def check_payments(
    session: Session, entity_id: int, payments: Sequence[PaymentInput], total: Decimal
) -> list[tuple[PaymentInput, BookstorePaymentMethod]]:
    methods = {row.id: row for row in session.scalars(select(BookstorePaymentMethod).where(
        BookstorePaymentMethod.entity_id == entity_id, BookstorePaymentMethod.is_active.is_(True),
    ))}
    if any(payment.method_id not in methods for payment in payments):
        raise CatalogError("Escolha outra forma de pagamento.")
    if not 1 <= len(payments) <= MAX_PAYMENTS or len({payment.method_id for payment in payments}) != len(payments):
        raise CatalogError("Uma venda tem até dois pagamentos, em formas diferentes.")
    if any(payment.amount <= 0 for payment in payments) or sum(payment.amount for payment in payments) != total:
        raise CatalogError("Os pagamentos não somam o total da venda. Confirme os valores.")
    for payment in payments:
        if not methods[payment.method_id].gives_change:
            if payment.tendered is not None:
                raise CatalogError(f"{methods[payment.method_id].name} não dá troco.")
        elif payment.tendered is None or not payment.amount <= payment.tendered <= MAX_AMOUNT:
            raise CatalogError("O valor recebido não chega para pagar a venda.")
    # O credito fica sempre no fim, e a ordem que separa estes pagamentos dos que se recebem depois.
    return sorted(
        ((payment, methods[payment.method_id]) for payment in payments), key=lambda row: row[1].is_credit)


def add_payment(
    session: Session, sale: BookstoreSale, cash: BookstoreCashSession, payment: PaymentInput,
    method: BookstorePaymentMethod, actor: Actor,
) -> None:
    session.add(BookstoreSalePayment(
        entity_id=sale.entity_id, sale_id=sale.id, cash_session_id=cash.id, payment_method_id=method.id,
        method_name=method.name, is_credit=method.is_credit, goes_to_drawer=method.goes_to_drawer,
        amount=payment.amount, tendered_amount=payment.tendered,
        change_amount=ZERO if payment.tendered is None else payment.tendered - payment.amount,
        received_by_user_id=actor.user_id, received_by_name=actor.name,
    ))
    session.flush()


def register_sale(
    session: Session, entity_id: int, request_id: str, lines: Sequence[SaleLineInput],
    payments: Sequence[PaymentInput], actor: Actor, any_discount: bool = False,
    customer: CustomerInput | None = None, checkin_id: int | None = None, voucher_id: int | None = None,
) -> BookstoreSale:
    """Regista a venda. Repetir o mesmo pedido devolve a que ja existe, sem vender outra vez.

    any_discount: a pessoa pode passar o limite de desconto da entidade. customer: so numa venda a credito.
    checkin_id: o check-in do cliente, que da pontos e deixa usar um voucher (docs/specs/livraria-pontos-v1.md).
    """
    lock_entity(session, entity_id)
    existing = session.scalar(select(BookstoreSale).where(
        BookstoreSale.entity_id == entity_id, BookstoreSale.client_request_id == request_id
    ))
    # Antes de qualquer outra regra: uma repeticao nao falha porque o preco ou o limite mudou entretanto.
    if existing is not None:
        if not _same_request(session, existing, lines, payments, customer, checkin_id, voucher_id):
            raise CatalogError(f"Este pagamento já ficou registado na venda {existing.document_number}, com outros valores.")
        if existing.status == "voided":
            raise CatalogError(f"Esta venda já tinha ficado registada, com o número {existing.number}, e foi anulada.")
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
    limit = Decimal("100") if any_discount else discount_limit(session, entity_id)
    for line in lines:
        product = products[line.product_number]
        if not product.is_active or product.price <= 0:
            raise CatalogError(f"{product.title} já não está à venda.")
        if product.price != line.price:
            raise CatalogError(f"O preço de {product.title} mudou. Confirme o novo total.")
        if line.quantity < 1 or (line.quantity > product.stock_quantity and not without_stock):
            raise CatalogError(f"{product.title}: só há {max(product.stock_quantity, 0)} em stock.")
        # Pela percentagem e nao pelo valor: num preco baixo, o arredondamento passa do limite.
        if not 0 <= line.percent <= limit:
            shown = f"{limit.normalize():f}".replace(".", ",")
            raise CatalogError(f"{product.title}: o desconto vai até {shown} %. Acima disso, só com autorização.")

    checkin = None if checkin_id is None else use_checkin(session, entity_id, checkin_id)
    campaigns = current_campaigns(session, entity_id)
    offers = [
        best_discount(campaigns, products[line.product_number].category_id, checkin is not None) for line in lines]
    # Sem isto, uma campanha que ja acabou passava por um desconto de quem vende.
    if any(offer != line.campaign for line, (offer, _) in zip(lines, offers)):
        raise CatalogError("As campanhas mudaram. Confirme o novo total; se o aviso voltar, recarregue a página.")
    if checkin is not None and customer is not None:
        raise CatalogError("Com check-in, o cliente é a pessoa que o fez.")
    if checkin is None and voucher_id is not None:
        raise CatalogError("Um voucher precisa do check-in da pessoa.")
    discounts = [line.discount for line in lines]
    vouchers = [ZERO] * len(lines)
    if checkin is not None:
        customer = CustomerInput(checkin_buyer(checkin))
        if voucher_id is not None:
            left = [line.price * line.quantity - discount for line, discount in zip(lines, discounts)]
            voucher = use_voucher(session, checkin, voucher_id, sum(left, ZERO))
            vouchers = voucher_shares(left, voucher.amount)
            discounts = [discount + share for discount, share in zip(discounts, vouchers)]
    subtotal = sum((line.price * line.quantity for line in lines), ZERO)
    total = subtotal - sum(discounts, ZERO)
    if total <= 0:
        raise CatalogError("O total não pode ser zero. Um livro oferecido regista-se em Compras e stock, Movimentos.")
    if subtotal > MAX_AMOUNT:
        raise CatalogError("O valor da venda é demasiado alto. Divida-a em duas.")
    paid = check_payments(session, entity_id, payments, total)
    if any(method.is_credit for _, method in paid):
        check_customer(session, entity_id, customer)
    elif customer is not None and checkin is None:
        raise CatalogError("Só uma venda a crédito leva o nome do cliente.")
    person_entity_id, member_id, customer_name, customer_phone = customer_fields(customer)
    last = session.scalar(select(func.max(BookstoreSale.number)).where(BookstoreSale.entity_id == entity_id))
    sale = BookstoreSale(
        entity_id=entity_id, number=(last or 0) + 1, client_request_id=request_id, cash_session_id=cash.id,
        seller_user_id=actor.user_id, seller_name=actor.name, subtotal=subtotal, discount_total=subtotal - total,
        total=total, customer_entity_id=person_entity_id, customer_member_id=member_id,
        customer_name=customer_name, customer_phone=customer_phone, checkin_id=checkin_id, voucher_id=voucher_id,
        points=0 if checkin is None else points_for(session, entity_id, [
            (line.price * line.quantity - discount, line.quantity,
             points_factor(campaigns, products[line.product_number].category_id))
            for line, discount in zip(lines, discounts)
        ]),
    )
    session.add(sale)
    session.flush()
    for position, (line, discount, share, offer) in enumerate(zip(lines, discounts, vouchers, offers), start=1):
        product = products[line.product_number]
        row = BookstoreSaleLine(
            entity_id=entity_id, sale_id=sale.id, line_number=position, product_id=product.id, title=product.title,
            quantity=line.quantity, unit_price=product.price, discount_amount=discount,
            campaign_name=offer[1] if offer[0] and offer[0] >= line.percent else None,
            voucher_amount=share, line_total=product.price * line.quantity - discount, unit_cost=product.average_cost,
        )
        session.add(row)
        session.flush()
        add_movement(session, product, "sale", -line.quantity, actor, sale_line_id=row.id)
    for payment, method in paid:
        add_payment(session, sale, cash, payment, method, actor)
    if not any(method.is_credit for _, method in paid):
        earn_points(session, sale)
    return sale


# ###################################################################################
# (3) ANULAR
# ###################################################################################
def void_sale(
    session: Session, entity_id: int, number: int, reason: str, returned: bool, actor: Actor
) -> BookstoreSale:
    """Devolve os livros ao stock e o dinheiro a pessoa, pela forma como pagou. O que ficou a credito deixa de se dever.

    returned: a pessoa confirmou que ja devolveu o cartao ou o MB WAY, que nao passam pela gaveta.
    """
    why = parse_reason(reason)
    cash = lock_open_cash(session, entity_id)
    if is_stale(cash):
        raise CatalogError("A caixa ficou aberta de outro dia. Feche-a antes de anular.")
    sale = get_sale(session, entity_id, number)
    if sale.status == "voided":
        raise CatalogError(f"A venda {sale.document_number} já foi anulada por {sale.voided_by_name}.")
    detail = sale_detail(session, sale)
    if not returned and any(not row.goes_to_drawer and not row.is_credit for row in detail.payments):
        raise CatalogError("Devolva primeiro o que não foi pago em dinheiro e confirme.")
    if detail.drawer > cash_totals(session, entity_id, [cash])[cash.id].expected:
        raise CatalogError("Não há dinheiro na gaveta para devolver. Reforce a caixa primeiro.")
    numbers = session.scalars(
        select(BookstoreProduct.number).where(BookstoreProduct.id.in_([line.product_id for line in detail.lines]))
    ).all()
    products = {row.id: row for row in lock_products(session, entity_id, numbers).values()}
    for line in detail.lines:
        add_movement(
            session, products[line.product_id], "void", line.quantity, actor,
            unit_cost=line.unit_cost, sale_line_id=line.id, reason=why,
        )
    if detail.drawer:
        session.add(BookstoreCashMovement(
            entity_id=entity_id, cash_session_id=cash.id, kind="refund", amount=detail.drawer, sale_id=sale.id,
            notes=f"{sale.document_number}: {why}", created_by_user_id=actor.user_id, created_by_name=actor.name,
        ))
    sale.status, sale.void_reason, sale.voided_at = "voided", why, datetime.now(timezone.utc)
    sale.voided_by_user_id, sale.voided_by_name = actor.user_id, actor.name
    sale.voided_cash_session_id = cash.id
    session.flush()
    undo_points(session, sale)
    return sale


__all__ = [
    "PaymentInput", "SaleDetail", "SaleLineInput", "add_payment", "check_payments", "discount_amount", "find_sales",
    "get_sale", "list_sales", "register_sale", "sale_detail", "sale_details", "sold_quantities", "void_sale",
]
