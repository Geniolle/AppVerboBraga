"""Relatorios da Cantina: vendas, artigos, ofertas, clientes, stock e dividas. docs/specs/cantina-pos-v1.md

So leitura. Uma anulacao conta no dia em que foi feita, com o sinal contrario: um mes ja entregue nunca muda.
O periodo e o formato do relatorio sao os da Livraria. Uma oferta nao e uma venda: so aparece no separador dela.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import (
    CanteenProduct, CanteenPurchase, CanteenPurchaseLine, CanteenSale, CanteenSaleLine, CanteenSalePayment,
)
from appgenesis.modules.bookstore.customers import customer_key, customer_names
from appgenesis.modules.bookstore.reports import (
    ALL_STOCK, DAY, IDLE_DAYS, LOW_STOCK, MONEY, NUMBER, PERCENT, TEXT, Column, Period, Report, parse_period, today,
)
from appgenesis.modules.canteen.cash import cash_day, is_later_payment
from appgenesis.modules.canteen.catalog import list_items, list_products, sort_key
from appgenesis.modules.canteen.credit import list_debts

ZERO, CENT = Decimal("0"), Decimal("0.01")
BY_PRODUCT, BY_BRAND, BY_CATEGORY = "artigo", "marca", "categoria"
# De A a Z, como todas as listas de escolha.
GROUPS = {BY_PRODUCT: "Artigo", BY_CATEGORY: "Categoria", BY_BRAND: "Marca"}
_GROUP_COLUMNS = {BY_BRAND: "brand_id", BY_CATEGORY: "category_id"}
STOCK_FILTERS = {
    LOW_STOCK: "Sem stock ou no mínimo",
    **{key: f"Parados há {days} dias" for key, days in IDLE_DAYS.items()},
    ALL_STOCK: "Todos os artigos com stock",
}


# ###################################################################################
# (1) VENDAS E ANULACOES DO PERIODO
# ###################################################################################
def _within(moment: Any, period: Period) -> tuple[Any, Any]:
    start, end = period.limits
    return moment >= start, moment < end


def _events(session: Session, entity_id: int, period: Period, *columns: Any, lines: bool = False) -> Iterator[Any]:
    """(sinal, dia, *columns): +1 no dia da venda e -1 no dia em que se anulou."""
    sale = CanteenSale
    for moment, sign in ((sale.sold_at, 1), (sale.voided_at, -1)):
        query = select(moment, *columns).where(
            sale.entity_id == entity_id, sale.kind == "sale", *_within(moment, period))
        if lines:
            query = query.join_from(sale, CanteenSaleLine, CanteenSaleLine.sale_id == sale.id)
        for at, *values in session.execute(query):
            yield sign, cash_day(at), *values


def _received(session: Session, entity_id: int, period: Period) -> tuple[dict[str, Decimal], Decimal, Decimal]:
    """O que se recebeu em cada forma de pagamento, menos o que se devolveu; as dividas recebidas; o credito liquido."""
    sale, payment = CanteenSale, CanteenSalePayment
    methods: dict[str, Decimal] = defaultdict(lambda: ZERO)
    here = select(func.sum(payment.amount)).where(payment.entity_id == entity_id)
    paid = payment.is_credit.is_(False)
    by_method = (
        select(payment.method_name, func.sum(payment.amount))
        .where(payment.entity_id == entity_id, paid).group_by(payment.method_name)
    )
    of_sale = (sale, sale.id == payment.sale_id)
    for name, amount in session.execute(by_method.where(*_within(payment.paid_at, period))):
        methods[name] += amount
    for name, amount in session.execute(by_method.join(*of_sale).where(*_within(sale.voided_at, period))):
        methods[name] -= amount

    def total(query: Any) -> Decimal:
        return session.scalar(query) or ZERO

    debts = total(here.where(paid, is_later_payment(), *_within(payment.paid_at, period)))
    lent = here.where(payment.is_credit.is_(True)).join(*of_sale)
    settled = here.where(paid, is_later_payment()).join(*of_sale)
    # Anular acaba com o que ainda se devia: o credito da venda menos o que ja se tinha recebido dele.
    credit = total(lent.where(*_within(sale.sold_at, period))) - (
        total(lent.where(*_within(sale.voided_at, period))) - total(settled.where(*_within(sale.voided_at, period)))
    )
    return dict(methods), debts, credit


def sales_report(session: Session, entity_id: int, period: Period) -> Report:
    sale, line = CanteenSale, CanteenSaleLine
    days: dict[date, list[Any]] = defaultdict(lambda: [0, 0, 0, ZERO, ZERO])
    for sign, day, discount, total in _events(session, entity_id, period, sale.discount_total, sale.total):
        row = days[day]
        row[0 if sign > 0 else 1] += 1
        row[3] += sign * discount
        row[4] += sign * total
    for sign, day, quantity in _events(session, entity_id, period, line.quantity, lines=True):
        days[day][2] += sign * quantity
    sold, voided, units, discount, total = (
        sum((row[place] for row in days.values()), start) for place, start in enumerate((0, 0, 0, ZERO, ZERO)))
    methods, debts, credit = _received(session, entity_id, period)
    return Report(
        columns=[
            Column("day", "Dia", DAY), Column("sales", "Vendas", NUMBER), Column("voided", "Anuladas", NUMBER),
            Column("units", "Artigos", NUMBER), Column("discount", "Descontos", MONEY),
            Column("total", "Total vendido", MONEY),
        ],
        rows=[(day, *days[day]) for day in sorted(days, reverse=True)],
        summary=[
            ("Total vendido", MONEY, total), ("Vendas", NUMBER, sold), ("Vendas anuladas", NUMBER, voided),
            ("Artigos", NUMBER, units), ("Descontos", MONEY, discount),
            *([("Vendido a crédito", MONEY, credit)] if credit else []),
            *([("Dívidas recebidas", MONEY, debts)] if debts else []),
            *((f"Recebido em {name}", MONEY, methods[name]) for name in sorted(methods, key=sort_key)),
        ],
        notes=["Uma venda anulada desconta no dia em que se anulou."],
    )


# ###################################################################################
# (2) ARTIGOS E MARGEM
# ###################################################################################
def _percent(part: Decimal, whole: Decimal) -> Decimal | None:
    return (part * 100 / whole).quantize(Decimal("0.1"), ROUND_HALF_UP) if whole > 0 else None


def products_report(session: Session, entity_id: int, period: Period, group: str = BY_PRODUCT) -> Report:
    line = CanteenSaleLine
    products = {row.id: row for row in list_products(session, entity_id)}
    names = {row.id: row.name for row in list_items(session, entity_id)}

    def group_of(product_id: int) -> tuple[Any, str]:
        product = products[product_id]
        if group == BY_PRODUCT:
            return product.id, product.title
        key = getattr(product, _GROUP_COLUMNS[group])
        return key, names.get(key, f"Sem {GROUPS[group].lower()}")

    groups: dict[tuple[Any, str], list[Any]] = defaultdict(lambda: [0, ZERO, ZERO])
    without_cost = 0
    for sign, _, product_id, quantity, total, unit_cost in _events(
        session, entity_id, period, line.product_id, line.quantity, line.line_total, line.unit_cost, lines=True
    ):
        row = groups[group_of(product_id)]
        row[0] += sign * quantity
        row[1] += sign * total
        # Arredondado por linha: qualquer agrupamento da sempre a mesma soma.
        row[2] += sign * (quantity * (unit_cost or ZERO)).quantize(CENT, ROUND_HALF_UP)
        without_cost += sign * quantity if unit_cost is None else 0
    quantity, total, cost = (
        sum((row[place] for row in groups.values()), start) for place, start in enumerate((0, ZERO, ZERO)))
    notes = ["Margem = vendas − custo dos artigos vendidos, sem separar o IVA. Perdas e ofertas não entram."]
    if without_cost > 0:
        units = "1 artigo vendido" if without_cost == 1 else f"{without_cost} artigos vendidos"
        notes.append(f"{units} sem custo conhecido: a margem real é menor.")
    return Report(
        columns=[
            Column("name", GROUPS[group]), Column("quantity", "Quantidade", NUMBER), Column("total", "Vendas", MONEY),
            Column("cost", "Custo", MONEY), Column("margin", "Margem", MONEY), Column("percent", "Margem %", PERCENT),
        ],
        rows=[
            (name, *row, row[1] - row[2], _percent(row[1] - row[2], row[1]))
            for (_, name), row in sorted(groups.items(), key=lambda item: (-item[1][1], sort_key(item[0][1])))
        ],
        summary=[
            ("Vendas", MONEY, total), ("Custo", MONEY, cost), ("Margem", MONEY, total - cost),
            ("Margem %", PERCENT, _percent(total - cost, total)), ("Artigos", NUMBER, quantity),
        ],
        notes=notes,
    )


# ###################################################################################
# (3) STOCK DE HOJE
# ###################################################################################
def _last_days(session: Session, entity_id: int) -> tuple[dict[int, date], dict[int, date]]:
    """O dia da ultima venda e o da ultima compra de cada artigo, sem as anuladas."""
    sale, line, purchase, purchase_line = CanteenSale, CanteenSaleLine, CanteenPurchase, CanteenPurchaseLine
    # Um menu vendido conta para os artigos que leva: o que saiu do stock e o que se mexeu.
    sold = session.execute(
        select(line.product_id, func.max(sale.sold_at)).join(sale, sale.id == line.sale_id)
        .where(sale.entity_id == entity_id, sale.status == "completed").group_by(line.product_id))
    bought = session.execute(
        select(purchase_line.product_id, func.max(purchase.purchased_on))
        .join(purchase, purchase.id == purchase_line.purchase_id)
        .where(purchase.entity_id == entity_id, purchase.voided_at.is_(None)).group_by(purchase_line.product_id))
    return {key: cash_day(at) for key, at in sold}, {key: day for key, day in bought}


def _rounded(value: Decimal | None) -> Decimal | None:
    return None if value is None else value.quantize(CENT, ROUND_HALF_UP)


def stock_report(session: Session, entity_id: int, choice: str = ALL_STOCK) -> Report:
    sold, bought = _last_days(session, entity_id)

    def is_wanted(row: CanteenProduct) -> bool:
        if choice == LOW_STOCK:
            return row.is_active and row.stock_quantity <= row.min_stock  # a mesma regra do Catalogo
        if choice in IDLE_DAYS:
            # Um artigo acabado de comprar ainda nao teve tempo de se vender.
            moves = [day for day in (sold.get(row.id), bought.get(row.id)) if day]
            last = max(moves) if moves else cash_day(row.created_at)
            return row.stock_quantity > 0 and last <= today() - timedelta(days=IDLE_DAYS[choice])
        return row.stock_quantity != 0

    rows = [
        (
            row.title, row.stock_quantity, row.min_stock, _rounded(row.average_cost),
            None if row.average_cost is None else _rounded(row.stock_quantity * row.average_cost), bought.get(row.id), sold.get(row.id),
        )
        for row in list_products(session, entity_id, packs=False) if is_wanted(row)
    ]
    rows.sort(key=lambda row: sort_key(row[0]))
    return Report(
        columns=[
            Column("title", "Artigo"), Column("stock", "Stock", NUMBER), Column("minimum", "Mínimo", NUMBER),
            Column("cost", "Custo médio", MONEY), Column("value", "Valor ao custo", MONEY),
            Column("bought", "Última compra", DAY), Column("sold", "Última venda", DAY),
        ],
        rows=rows,
        summary=[
            ("Valor ao custo", MONEY, sum((row[4] or ZERO for row in rows), ZERO)),
            ("Unidades", NUMBER, sum(row[1] for row in rows)), ("Artigos", NUMBER, len(rows)),
        ],
        notes=["O stock é o de agora. Um artigo sem custo conhecido não entra no valor."],
    )


# ###################################################################################
# (4) DIVIDAS DE HOJE
# ###################################################################################
def debts_report(session: Session, entity_id: int) -> Report:
    """Uma linha por pessoa. Os telefones nao saem daqui."""
    people: dict[tuple[str, str], list[Any]] = {}
    for debt in list_debts(session, entity_id):
        sale = debt.detail.sale
        row = people.setdefault(customer_key(sale), [debt.detail.customer_name, [], cash_day(sale.sold_at), ZERO])
        row[1].append(sale.document_number)
        row[2] = min(row[2], cash_day(sale.sold_at))
        row[3] += debt.detail.due
    rows = [(name, ", ".join(numbers), since, due) for name, numbers, since, due in people.values()]
    return Report(
        columns=[
            Column("name", "Cliente"), Column("unpaid", "Vendas por pagar"), Column("since", "Deve desde", DAY),
            Column("due", "Deve", MONEY),
        ],
        rows=rows,
        summary=[
            ("Total por receber", MONEY, sum((row[3] for row in rows), ZERO)), ("Clientes", NUMBER, len(rows)),
        ],
        notes=["As dívidas são as de agora. Recebem-se no ponto de venda."],
    )


# ###################################################################################
# (5) QUEM COMPROU
# ###################################################################################
def customers_report(session: Session, entity_id: int, period: Period) -> Report:
    """Uma linha por pessoa: so as vendas a credito identificam quem compra."""
    sale = CanteenSale
    sales = {
        row.id: row for moment in (sale.sold_at, sale.voided_at)
        for row in session.scalars(select(sale).where(sale.entity_id == entity_id, sale.kind == "sale", *_within(moment, period)))
    }
    names = customer_names(session, sales.values())
    people: dict[tuple[str, str], list[Any]] = {}
    unknown = 0
    for sign, day, sale_id, total in _events(session, entity_id, period, sale.id, sale.total):
        if sale_id not in names:
            unknown += sign
            continue
        bought = sales[sale_id]
        row = people.setdefault(customer_key(bought), [names[sale_id], 0, ZERO, None])
        row[1] += sign
        row[2] += sign * total
        if sign > 0:
            row[3] = max(row[3] or day, day)
    rows = [(name, count, last, total) for name, count, total, last in people.values()]
    rows.sort(key=lambda row: (-row[3], sort_key(row[0])))
    return Report(
        columns=[
            Column("name", "Cliente"), Column("sales", "Compras", NUMBER), Column("last", "Última compra", DAY),
            Column("total", "Total comprado", MONEY),
        ],
        rows=rows,
        summary=[
            ("Total comprado", MONEY, sum((row[3] for row in rows), ZERO)), ("Clientes", NUMBER, len(rows)),
            ("Compras com cliente", NUMBER, sum(row[1] for row in rows)), ("Compras sem cliente", NUMBER, unknown),
        ],
        notes=[
            "O cliente só fica na venda quando compra a crédito.",
            "Uma venda anulada desconta no dia em que se anulou.",
        ],
    )


# ###################################################################################
# (6) OFERTAS
# ###################################################################################
def gifts_report(session: Session, entity_id: int, period: Period) -> Report:
    """As ofertas do ponto de venda, sem as anuladas."""
    sale, line = CanteenSale, CanteenSaleLine
    found = session.execute(
        select(sale, func.sum(line.quantity)).join(line, line.sale_id == sale.id)
        .where(
            sale.entity_id == entity_id, sale.kind == "gift", sale.status == "completed", *_within(sale.sold_at, period))
        .group_by(sale.id).order_by(sale.sold_at.desc(), sale.id.desc())
    ).all()
    rows = [(row.gift_reason, cash_day(row.sold_at), row.seller_name, units, row.subtotal) for row, units in found]
    return Report(
        columns=[
            Column("name", "Motivo"), Column("day", "Dia", DAY), Column("by", "Registada por"),
            Column("units", "Artigos", NUMBER), Column("value", "Valor", MONEY),
        ],
        rows=rows,
        summary=[
            ("Valor oferecido", MONEY, sum((row[4] for row in rows), ZERO)), ("Ofertas", NUMBER, len(rows)),
            ("Artigos", NUMBER, sum(row[3] for row in rows)),
        ],
        notes=["O valor é o preço de venda do que se ofereceu. Não entra nas vendas nem na caixa."],
    )


__all__ = [
    "ALL_STOCK", "BY_PRODUCT", "DAY", "GROUPS", "MONEY", "NUMBER", "PERCENT", "STOCK_FILTERS", "TEXT", "Column", "Period",
    "Report", "customers_report", "debts_report", "gifts_report", "parse_period", "products_report", "sales_report",
    "stock_report", "today",
]
