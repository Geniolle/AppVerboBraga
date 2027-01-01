"""Vendas e ofertas da Cantina. docs/specs/cantina-pos-v1.md

Uma venda e uma so transacao: artigos bloqueados, stock e preco confirmados, venda, pagamentos e movimentos.
Um menu sai do stock pelos artigos que o compoem. Uma oferta e uma venda sem pagamento, com motivo.
Anular e outra transacao: volta ao stock o que saiu nessa venda, mesmo que o menu tenha mudado, e o dinheiro sai da caixa
aberta nesse momento. O que se recebe depois de uma venda a credito entra em credit.py. Nenhuma funcao faz commit.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import (
    CanteenBuyerEntity, CanteenCashMovement, CanteenCashSession, CanteenPaymentMethod, CanteenProduct, CanteenSale,
    CanteenSaleLine, CanteenSalePayment, CanteenStockMovement,
)
from appgenesis.modules.bookstore.catalog import CatalogError, lock_entity
from appgenesis.modules.bookstore.customers import CustomerInput, check_customer, customer_fields, customer_names
from appgenesis.modules.bookstore.points import CANTEEN, checkin_buyer, use_checkin
from appgenesis.modules.bookstore.sales import MAX_PAYMENTS, PaymentInput, discount_amount
from appgenesis.modules.canteen.cash import MAX_AMOUNT, cash_totals, is_stale, lock_open_cash
from appgenesis.modules.canteen.catalog import pack_contents, pack_cost
from appgenesis.modules.canteen.settings import read_settings
from appgenesis.modules.canteen.stock import Actor, add_movement, lock_products, parse_reason

BEST_SELLERS_DAYS = 180
RECENT_SALES = 50
ZERO = Decimal("0")


@dataclass(frozen=True)
class SaleLineInput:
    """price e o preco que a pessoa via no ecra. percent e o desconto dado por quem vende, de 0 a 100."""

    product_number: int
    quantity: int
    price: Decimal
    percent: Decimal = ZERO

    @property
    def discount(self) -> Decimal:
        return discount_amount(self.price, self.quantity, self.percent)


@dataclass
class SaleDetail:
    """Uma venda com os artigos e os pagamentos, pela ordem em que foram feitos."""

    sale: CanteenSale
    lines: list[CanteenSaleLine] = field(default_factory=list)
    payments: list[CanteenSalePayment] = field(default_factory=list)
    customer_name: str = ""

    @property
    def original(self) -> list[CanteenSalePayment]:
        """Os pagamentos feitos na venda. O credito e sempre o ultimo: os que vem depois sao dividas recebidas."""
        for position, row in enumerate(self.payments, start=1):
            if row.is_credit:
                return self.payments[:position]
        return self.payments

    @property
    def later(self) -> list[CanteenSalePayment]:
        return self.payments[len(self.original):]

    @property
    def paid(self) -> Decimal:
        return sum((row.amount for row in self.payments if not row.is_credit), ZERO)

    @property
    def due(self) -> Decimal:
        """O que falta pagar. Uma venda anulada nao deve nada."""
        return ZERO if self.sale.status == "voided" else self.sale.total - self.paid

    @property
    def drawer(self) -> Decimal:
        """O que se devolve em dinheiro se a venda for anulada."""
        return sum((row.amount for row in self.payments if row.goes_to_drawer), ZERO)


# ###################################################################################
# (1) LEITURA
# ###################################################################################
def sold_quantities(session: Session, entity_id: int) -> dict[int, int]:
    """Unidades vendidas ha pouco, por id do artigo: a ordem de Mais vendidos."""
    since = datetime.now(timezone.utc) - timedelta(days=BEST_SELLERS_DAYS)
    return {product_id: quantity for product_id, quantity in session.execute(
        select(CanteenSaleLine.product_id, func.sum(CanteenSaleLine.quantity))
        .join(CanteenSale, CanteenSale.id == CanteenSaleLine.sale_id)
        .where(CanteenSale.entity_id == entity_id, CanteenSale.kind == "sale", CanteenSale.status == "completed",
               CanteenSale.sold_at >= since)
        .group_by(CanteenSaleLine.product_id)
    )}


def sale_details(session: Session, sales: Sequence[CanteenSale]) -> list[SaleDetail]:
    names = customer_names(session, sales)
    details = {sale.id: SaleDetail(sale, customer_name=names.get(sale.id, "")) for sale in sales}
    for line in session.scalars(
        select(CanteenSaleLine).where(CanteenSaleLine.sale_id.in_(details)).order_by(CanteenSaleLine.line_number)
    ):
        details[line.sale_id].lines.append(line)
    for payment in session.scalars(
        select(CanteenSalePayment).where(CanteenSalePayment.sale_id.in_(details)).order_by(CanteenSalePayment.id)
    ):
        details[payment.sale_id].payments.append(payment)
    return list(details.values())


def sale_detail(session: Session, sale: CanteenSale) -> SaleDetail:
    return sale_details(session, [sale])[0]


def get_sale(session: Session, entity_id: int, number: int) -> CanteenSale:
    """Com a entidade ja bloqueada: le o que ficou gravado, e nao uma copia anterior."""
    sale = session.scalar(
        select(CanteenSale).where(CanteenSale.entity_id == entity_id, CanteenSale.number == number)
        .execution_options(populate_existing=True)
    )
    if sale is None:
        raise CatalogError("Esta venda não existe.")
    return sale


def list_sales(session: Session, cash: CanteenCashSession) -> list[SaleDetail]:
    """As vendas de uma caixa, a mais recente primeiro."""
    return sale_details(session, session.scalars(
        select(CanteenSale)
        .where(CanteenSale.entity_id == cash.entity_id, CanteenSale.cash_session_id == cash.id)
        .order_by(CanteenSale.number.desc())
    ).all())


def find_sales(session: Session, entity_id: int, number: int | None = None) -> list[SaleDetail]:
    """As ultimas vendas da entidade, ou so a que tem este numero."""
    query = select(CanteenSale).where(CanteenSale.entity_id == entity_id)
    if number is not None:
        query = query.where(CanteenSale.number == number)
    return sale_details(session, session.scalars(query.order_by(CanteenSale.number.desc()).limit(RECENT_SALES)).all())


# ###################################################################################
# (2) VENDER
# ###################################################################################
def _same_request(
    session: Session, sale: CanteenSale, lines: Sequence[SaleLineInput], payments: Sequence[PaymentInput],
    customer: CustomerInput | None, gift_reason: str | None, checkin_id: int | None,
) -> bool:
    """O mesmo identificador com outro conteudo nao e uma repeticao: responder com sucesso perdia artigos."""
    detail = sale_detail(session, sale)
    numbers = dict(session.execute(
        select(CanteenProduct.id, CanteenProduct.number)
        .where(CanteenProduct.id.in_([line.product_id for line in detail.lines]))
    ).all())
    return (
        {numbers[row.product_id]: (row.quantity, row.unit_price, row.discount_amount) for row in detail.lines}
        == {row.product_number: (row.quantity, row.price, row.price * row.quantity if gift_reason else row.discount)
            for row in lines}
        and {row.payment_method_id: (row.amount, row.tendered_amount) for row in detail.original}
        == {row.method_id: (row.amount, row.tendered) for row in payments}
        and (sale.gift_reason, sale.checkin_id) == (gift_reason, checkin_id)
        # Com check-in, a pessoa e a do codigo e nao vem no pedido.
        and (checkin_id is not None
             or (sale.customer_entity_id, sale.customer_member_id, sale.customer_name, sale.customer_phone)
             == customer_fields(customer))
    )


def check_payments(
    session: Session, entity_id: int, payments: Sequence[PaymentInput], total: Decimal
) -> list[tuple[PaymentInput, CanteenPaymentMethod]]:
    methods = {row.id: row for row in session.scalars(select(CanteenPaymentMethod).where(
        CanteenPaymentMethod.entity_id == entity_id, CanteenPaymentMethod.is_active.is_(True),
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
    session: Session, sale: CanteenSale, cash: CanteenCashSession, payment: PaymentInput,
    method: CanteenPaymentMethod, actor: Actor,
) -> None:
    session.add(CanteenSalePayment(
        entity_id=sale.entity_id, sale_id=sale.id, cash_session_id=cash.id, payment_method_id=method.id,
        method_name=method.name, is_credit=method.is_credit, goes_to_drawer=method.goes_to_drawer,
        amount=payment.amount, tendered_amount=payment.tendered,
        change_amount=ZERO if payment.tendered is None else payment.tendered - payment.amount,
        received_by_user_id=actor.user_id, received_by_name=actor.name,
    ))
    session.flush()


def _lock_sale_products(
    session: Session, entity_id: int, lines: Sequence[SaleLineInput]
) -> tuple[dict[int, CanteenProduct], dict[int, list[tuple[CanteenProduct, int]]]]:
    """Os artigos da venda, por numero, e o que cada um tira do stock: ele proprio ou, num menu, os seus artigos.

    Bloqueia tudo de uma vez, por id, para duas vendas de menus com artigos comuns nunca se cruzarem.
    """
    lock_entity(session, entity_id)
    wanted = {line.product_number for line in lines}
    packs = session.scalars(select(CanteenProduct.id).where(
        CanteenProduct.entity_id == entity_id, CanteenProduct.number.in_(wanted), CanteenProduct.is_pack.is_(True)
    )).all()
    contents = pack_contents(session, entity_id, packs) if packs else {}
    parts = {product.number for rows in contents.values() for product, _ in rows}
    locked = lock_products(session, entity_id, wanted | parts)
    return {number: locked[number] for number in wanted}, {
        number: [(locked[product.number], quantity) for product, quantity in contents.get(locked[number].id, [])]
        if locked[number].is_pack else [(locked[number], 1)]
        for number in wanted
    }


def _check_stock(
    lines: Sequence[SaleLineInput], parts: dict[int, list[tuple[CanteenProduct, int]]]
) -> None:
    """Soma o que toda a venda tira de cada artigo: o mesmo cafe pode sair avulso e em dois menus."""
    needed: dict[int, int] = {}
    products: dict[int, CanteenProduct] = {}
    for line in lines:
        for product, quantity in parts[line.product_number]:
            products[product.id] = product
            needed[product.id] = needed.get(product.id, 0) + line.quantity * quantity
    for product_id, quantity in needed.items():
        product = products[product_id]
        if quantity > product.stock_quantity:
            raise CatalogError(f"{product.title}: só há {max(product.stock_quantity, 0)} em stock.")


def register_sale(
    session: Session, entity_id: int, request_id: str, lines: Sequence[SaleLineInput],
    payments: Sequence[PaymentInput], actor: Actor, can_edit: bool = False,
    customer: CustomerInput | None = None, gift: str | None = None, checkin_id: int | None = None,
) -> CanteenSale:
    """Regista a venda. Repetir o mesmo pedido devolve a que ja existe, sem vender outra vez.

    can_edit: a pessoa pode passar o limite de desconto e oferecer, mesmo quando quem vende nao pode.
    customer: so numa venda a credito. gift: o motivo de uma oferta, que nao tem pagamentos; None numa venda.
    checkin_id: o check-in de quem compra, em qualquer forma de pagamento. So identifica: nao da pontos.
    """
    reason = None if gift is None else parse_reason(gift)
    lock_entity(session, entity_id)
    existing = session.scalar(select(CanteenSale).where(
        CanteenSale.entity_id == entity_id, CanteenSale.client_request_id == request_id
    ))
    # Antes de qualquer outra regra: uma repeticao nao falha porque o preco ou o limite mudou entretanto.
    if existing is not None:
        if not _same_request(session, existing, lines, payments, customer, reason, checkin_id):
            raise CatalogError(f"Este pedido já ficou registado em {existing.document_number}, com outros valores.")
        if existing.status == "voided":
            raise CatalogError(f"Esta venda já tinha ficado registada, com o número {existing.number}, e foi anulada.")
        return existing
    cash = lock_open_cash(session, entity_id)
    if is_stale(cash):
        raise CatalogError("A caixa ficou aberta de outro dia. Feche-a antes de vender.")
    if not lines:
        raise CatalogError("Junte pelo menos um artigo.")
    if len({line.product_number for line in lines}) != len(lines):
        raise CatalogError("O mesmo artigo aparece duas vezes na venda.")
    options = read_settings(session, entity_id)
    if reason and not (can_edit or options.sellers_can_gift):
        raise CatalogError("Não tem acesso para registar ofertas.")
    products, parts = _lock_sale_products(session, entity_id, lines)
    limit = Decimal("100") if can_edit else options.discount_limit
    for line in lines:
        product = products[line.product_number]
        if not product.is_active or not product.is_final or product.price <= 0 or not parts[line.product_number]:
            raise CatalogError(f"{product.title} já não está à venda.")
        if product.price != line.price:
            raise CatalogError(f"O preço de {product.title} mudou. Confirme o novo total.")
        if line.quantity < 1:
            raise CatalogError(f"{product.title}: indique a quantidade.")
        # Pela percentagem e nao pelo valor: num preco baixo, o arredondamento passa do limite.
        if not 0 <= line.percent <= limit:
            shown = f"{limit.normalize():f}".replace(".", ",")
            raise CatalogError(f"{product.title}: o desconto vai até {shown} %. Acima disso, só com autorização.")
    if not options.sell_without_stock:
        _check_stock(lines, parts)
    subtotal = sum((line.price * line.quantity for line in lines), ZERO)
    if subtotal > MAX_AMOUNT:
        raise CatalogError("O valor da venda é demasiado alto. Divida-a em duas.")
    # Uma oferta guarda o valor que se deixou de receber como desconto.
    discounts = [line.price * line.quantity if reason else line.discount for line in lines]
    total = subtotal - sum(discounts, ZERO)
    if reason:
        if payments or customer is not None or checkin_id is not None:
            raise CatalogError("Uma oferta não tem pagamento nem cliente.")
        paid = []
    else:
        if total <= 0:
            raise CatalogError("O total não pode ser zero. Para oferecer, use Oferta.")
        paid = check_payments(session, entity_id, payments, total)
        if checkin_id is not None:
            if customer is not None:
                raise CatalogError("Com check-in, o cliente é quem o fez.")
            customer = CustomerInput(checkin_buyer(use_checkin(session, entity_id, checkin_id, CANTEEN)))
        if any(method.is_credit for _, method in paid):
            check_customer(session, entity_id, customer, CanteenBuyerEntity)
        elif customer is not None and checkin_id is None:
            raise CatalogError("Só uma venda a crédito leva o nome do cliente.")
    person_entity_id, member_id, customer_name, customer_phone = customer_fields(customer)
    last = session.scalar(select(func.max(CanteenSale.number)).where(CanteenSale.entity_id == entity_id))
    sale = CanteenSale(
        entity_id=entity_id, number=(last or 0) + 1, client_request_id=request_id, cash_session_id=cash.id,
        kind="gift" if reason else "sale", gift_reason=reason,
        seller_user_id=actor.user_id, seller_name=actor.name, subtotal=subtotal, discount_total=subtotal - total,
        total=total, customer_entity_id=person_entity_id, customer_member_id=member_id,
        customer_name=customer_name, customer_phone=customer_phone, checkin_id=checkin_id,
    )
    session.add(sale)
    session.flush()
    for position, (line, discount) in enumerate(zip(lines, discounts), start=1):
        product, used = products[line.product_number], parts[line.product_number]
        row = CanteenSaleLine(
            entity_id=entity_id, sale_id=sale.id, line_number=position, product_id=product.id, title=product.title,
            quantity=line.quantity, unit_price=product.price, discount_amount=discount,
            line_total=product.price * line.quantity - discount, unit_cost=pack_cost(used),
        )
        session.add(row)
        session.flush()
        for part, quantity in used:
            add_movement(
                session, part, "gift" if reason else "sale", -line.quantity * quantity, actor, sale_line_id=row.id,
                reason=reason,
            )
    for payment, method in paid:
        add_payment(session, sale, cash, payment, method, actor)
    return sale


# ###################################################################################
# (3) ANULAR
# ###################################################################################
def void_sale(
    session: Session, entity_id: int, number: int, reason: str, returned: bool, actor: Actor
) -> CanteenSale:
    """Devolve os artigos ao stock e o dinheiro a pessoa, pela forma como pagou. O que ficou a credito deixa de se dever.

    returned: a pessoa confirmou que ja devolveu o cartao ou o MB WAY, que nao passam pela gaveta.
    """
    why = parse_reason(reason)
    cash = lock_open_cash(session, entity_id)
    if is_stale(cash):
        raise CatalogError("A caixa ficou aberta de outro dia. Feche-a antes de anular.")
    sale = get_sale(session, entity_id, number)
    if sale.status == "voided":
        raise CatalogError(f"{sale.document_number} já foi anulada por {sale.voided_by_name}.")
    detail = sale_detail(session, sale)
    if not returned and any(not row.goes_to_drawer and not row.is_credit for row in detail.payments):
        raise CatalogError("Devolva primeiro o que não foi pago em dinheiro e confirme.")
    if detail.drawer > cash_totals(session, entity_id, [cash])[cash.id].expected:
        raise CatalogError("Não há dinheiro na gaveta para devolver. Reforce a caixa primeiro.")
    # O que saiu mesmo nesta venda, e nao o que o menu leva hoje.
    left = session.scalars(
        select(CanteenStockMovement).where(
            CanteenStockMovement.entity_id == entity_id,
            CanteenStockMovement.sale_line_id.in_([line.id for line in detail.lines]),
            CanteenStockMovement.kind.in_(("sale", "gift")),
        ).order_by(CanteenStockMovement.id)
    ).all()
    numbers = session.scalars(
        select(CanteenProduct.number).where(CanteenProduct.id.in_([row.product_id for row in left]))
    ).all()
    products = {row.id: row for row in lock_products(session, entity_id, numbers).values()}
    for row in left:
        add_movement(
            session, products[row.product_id], "void", -row.quantity, actor,
            unit_cost=row.unit_cost, sale_line_id=row.sale_line_id, reason=why,
        )
    if detail.drawer:
        session.add(CanteenCashMovement(
            entity_id=entity_id, cash_session_id=cash.id, kind="refund", amount=detail.drawer, sale_id=sale.id,
            notes=f"{sale.document_number}: {why}", created_by_user_id=actor.user_id, created_by_name=actor.name,
        ))
    sale.status, sale.void_reason, sale.voided_at = "voided", why, datetime.now(timezone.utc)
    sale.voided_by_user_id, sale.voided_by_name = actor.user_id, actor.name
    sale.voided_cash_session_id = cash.id
    session.flush()
    return sale


__all__ = [
    "SaleDetail", "SaleLineInput", "add_payment", "check_payments", "find_sales",
    "get_sale", "list_sales", "register_sale", "sale_detail", "sale_details", "sold_quantities", "void_sale",
]
