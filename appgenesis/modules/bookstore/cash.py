"""Caixa da Livraria: abrir, reforcar, retirar e fechar. docs/specs/livraria-pos-v1.md

Nenhuma funcao faz commit. Todas bloqueiam a entidade: uma venda e um fecho nunca se cruzam.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, aliased

from appgenesis.models import (
    BookstoreCashMovement, BookstoreCashSession, BookstoreSale, BookstoreSaleLine, BookstoreSalePayment,
)
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, lock_entity
from appgenesis.modules.bookstore.stock import Actor

# Notas e moedas de euro, em centimos.
DENOMINATIONS = (20000, 10000, 5000, 2000, 1000, 500, 200, 100, 50, 20, 10, 5, 2, 1)
MAX_PIECES = 9999
MAX_AMOUNT = Decimal("99999.99")
# O dia da caixa acaba as 05:00: uma vigilia que passa da meia-noite continua na mesma caixa.
DAY_STARTS_AT = timedelta(hours=5)
ZERO = Decimal("0")


@dataclass
class CashTotals:
    """As contas de uma caixa, sempre refeitas a partir das vendas e dos movimentos.

    O que se vendeu fica como estava, mesmo que a venda se anule depois. A anulacao conta na caixa onde foi feita:
    anular hoje uma venda de ontem nao muda a caixa de ontem, ja fechada.
    """

    opening: Decimal
    # (nome, valor, se entra na gaveta). Tudo o que se recebeu aqui, com as dividas.
    methods: list[tuple[str, Decimal, bool]] = field(default_factory=list)
    # A parte de methods que paga vendas a credito ja feitas.
    debts: list[tuple[str, Decimal, bool]] = field(default_factory=list)
    # O mesmo, das vendas anuladas nesta caixa.
    refunds: list[tuple[str, Decimal, bool]] = field(default_factory=list)
    movements: dict[str, Decimal] = field(default_factory=dict)
    sales_count: int = 0
    voided_count: int = 0
    # Ja sem as anulacoes feitas nesta caixa. Fica negativo se so se anularam vendas de outro dia.
    sales_total: Decimal = ZERO
    books: int = 0
    # O que ficou por pagar nas vendas daqui, e o que se deixou de dever por se anularem aqui.
    credit: Decimal = ZERO
    credit_cancelled: Decimal = ZERO

    @property
    def drawer_debts(self) -> Decimal:
        return sum((amount for _, amount, in_drawer in self.debts if in_drawer), ZERO)

    @property
    def drawer_sales(self) -> Decimal:
        """So as vendas daqui: o dinheiro das dividas aparece a parte."""
        return sum((amount for _, amount, in_drawer in self.methods if in_drawer), ZERO) - self.drawer_debts

    @property
    def debts_total(self) -> Decimal:
        return sum((amount for _, amount, _ in self.debts), ZERO)

    @property
    def expected(self) -> Decimal:
        """O dinheiro que tem de estar na gaveta quando se conta. Cartao e MB WAY nao contam.

        A entrega do fecho (closing_handover) sai depois da contagem: nao entra aqui.
        """
        return (
            self.opening + self.drawer_sales + self.drawer_debts + self.movements.get("reinforcement", ZERO)
            - self.movements.get("refund", ZERO) - self.movements.get("handover", ZERO)
        )


# ###################################################################################
# (1) LEITURA
# ###################################################################################
def cash_day(moment: datetime) -> date:
    aware = moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    return (aware.astimezone(ZoneInfo("Europe/Lisbon")) - DAY_STARTS_AT).date()


def is_stale(cash: BookstoreCashSession) -> bool:
    """Ficou aberta noutro dia: tem de se fechar antes de vender."""
    return cash.status == "open" and cash_day(cash.opened_at) != cash_day(datetime.now(timezone.utc))


def current_cash(session: Session, entity_id: int) -> BookstoreCashSession | None:
    return session.scalar(
        select(BookstoreCashSession)
        .where(BookstoreCashSession.entity_id == entity_id, BookstoreCashSession.status == "open")
        .execution_options(populate_existing=True)
    )


def list_cash(session: Session, entity_id: int) -> list[BookstoreCashSession]:
    return list(session.scalars(
        select(BookstoreCashSession).where(BookstoreCashSession.entity_id == entity_id)
        .order_by(BookstoreCashSession.number.desc())
    ))


def last_counted(session: Session, entity_id: int) -> Decimal:
    """O dinheiro que ficou na gaveta no ultimo fecho, ja sem o que se entregou: a sugestao para abrir."""
    cash = session.scalar(
        select(BookstoreCashSession)
        .where(BookstoreCashSession.entity_id == entity_id, BookstoreCashSession.status == "closed")
        .order_by(BookstoreCashSession.number.desc()).limit(1)
    )
    if cash is None:
        return ZERO
    delivered = session.scalar(
        select(func.sum(BookstoreCashMovement.amount)).where(
            BookstoreCashMovement.entity_id == entity_id, BookstoreCashMovement.cash_session_id == cash.id,
            BookstoreCashMovement.kind == "closing_handover",
        )
    )
    return cash.counted_amount - (delivered or ZERO)


def list_cash_movements(session: Session, cash: BookstoreCashSession) -> list[BookstoreCashMovement]:
    return list(session.scalars(
        select(BookstoreCashMovement)
        .where(BookstoreCashMovement.entity_id == cash.entity_id, BookstoreCashMovement.cash_session_id == cash.id)
        .order_by(BookstoreCashMovement.id)
    ))


def is_later_payment():
    """Um pagamento feito depois do credito da mesma venda: uma divida recebida."""
    credit = aliased(BookstoreSalePayment)
    first = (
        select(func.min(credit.id)).where(
            credit.entity_id == BookstoreSalePayment.entity_id, credit.sale_id == BookstoreSalePayment.sale_id,
            credit.is_credit.is_(True),
        )
        .correlate(BookstoreSalePayment).scalar_subquery()
    )
    return BookstoreSalePayment.id > first


def list_received_debts(session: Session, cash: BookstoreCashSession) -> list[tuple[BookstoreSalePayment, int]]:
    """As dividas recebidas nesta caixa, com o numero da venda."""
    payment = BookstoreSalePayment
    return [(row, number) for row, number in session.execute(
        select(payment, BookstoreSale.number).join(BookstoreSale, BookstoreSale.id == payment.sale_id)
        .where(payment.entity_id == cash.entity_id, payment.cash_session_id == cash.id, is_later_payment())
        .order_by(payment.id)
    )]


def cash_totals(session: Session, entity_id: int, rows: list[BookstoreCashSession]) -> dict[int, CashTotals]:
    """As contas de cada caixa, por id."""
    totals = {row.id: CashTotals(opening=row.opening_amount) for row in rows}
    payment, sale, line, movement = (
        BookstoreSalePayment, BookstoreSale, BookstoreSaleLine, BookstoreCashMovement,
    )
    paid = (payment.entity_id == entity_id, payment.is_credit.is_(False))
    by_method = (payment.method_name, payment.goes_to_drawer)
    in_order = (payment.goes_to_drawer.desc(), payment.method_name)
    received = (
        select(payment.cash_session_id, *by_method, func.sum(payment.amount))
        .where(*paid, payment.cash_session_id.in_(totals))
        .group_by(payment.cash_session_id, *by_method).order_by(*in_order)
    )
    for cash_id, name, in_drawer, amount in session.execute(received):
        totals[cash_id].methods.append((name, amount, in_drawer))
    for cash_id, name, in_drawer, amount in session.execute(received.where(is_later_payment())):
        totals[cash_id].debts.append((name, amount, in_drawer))
    for cash_id, amount in session.execute(
        select(payment.cash_session_id, func.sum(payment.amount))
        .where(payment.entity_id == entity_id, payment.is_credit.is_(True), payment.cash_session_id.in_(totals))
        .group_by(payment.cash_session_id)
    ):
        totals[cash_id].credit = amount
    owed = case((payment.is_credit.is_(True), payment.amount), (is_later_payment(), -payment.amount), else_=0)
    for cash_id, amount in session.execute(
        select(sale.voided_cash_session_id, func.sum(owed)).join(sale, sale.id == payment.sale_id)
        .where(payment.entity_id == entity_id, sale.voided_cash_session_id.in_(totals))
        .group_by(sale.voided_cash_session_id)
    ):
        totals[cash_id].credit_cancelled = amount
    for cash_id, name, in_drawer, amount in session.execute(
        select(sale.voided_cash_session_id, *by_method, func.sum(payment.amount))
        .join(sale, sale.id == payment.sale_id)
        .where(*paid, sale.voided_cash_session_id.in_(totals))
        .group_by(sale.voided_cash_session_id, *by_method).order_by(*in_order)
    ):
        totals[cash_id].refunds.append((name, amount, in_drawer))
    for cash_id, kind, amount in session.execute(
        select(movement.cash_session_id, movement.kind, func.sum(movement.amount))
        .where(movement.entity_id == entity_id, movement.cash_session_id.in_(totals))
        .group_by(movement.cash_session_id, movement.kind)
    ):
        totals[cash_id].movements[kind] = amount
    # Vendido aqui, menos o que aqui se anulou.
    for cash_column, sign in ((sale.cash_session_id, 1), (sale.voided_cash_session_id, -1)):
        here = (sale.entity_id == entity_id, cash_column.in_(totals))
        for cash_id, count, amount in session.execute(
            select(cash_column, func.count(), func.sum(sale.total)).where(*here).group_by(cash_column)
        ):
            if sign > 0:
                totals[cash_id].sales_count = count
            else:
                totals[cash_id].voided_count = count
            totals[cash_id].sales_total += sign * amount
        for cash_id, books in session.execute(
            select(cash_column, func.sum(line.quantity)).join(line, line.sale_id == sale.id)
            .where(*here).group_by(cash_column)
        ):
            totals[cash_id].books += sign * books
    return totals


# ###################################################################################
# (2) GRAVACAO
# ###################################################################################
def lock_open_cash(session: Session, entity_id: int) -> BookstoreCashSession:
    lock_entity(session, entity_id)
    cash = current_cash(session, entity_id)
    if cash is None:
        raise CatalogError("A caixa está fechada. Abra a caixa primeiro.")
    return cash


def _amount(value: Decimal, minimum: Decimal = ZERO) -> Decimal:
    if not minimum <= value <= MAX_AMOUNT:
        raise CatalogError("Indique um valor válido.")
    return value


def open_cash(session: Session, entity_id: int, opening: Decimal, actor: Actor) -> BookstoreCashSession:
    lock_entity(session, entity_id)
    other = current_cash(session, entity_id)
    if other is not None:
        raise CatalogError(f"A caixa já está aberta, por {other.opened_by_name}.")
    last = session.scalar(
        select(func.max(BookstoreCashSession.number)).where(BookstoreCashSession.entity_id == entity_id)
    )
    cash = BookstoreCashSession(
        entity_id=entity_id, number=(last or 0) + 1, opening_amount=_amount(opening),
        opened_by_user_id=actor.user_id, opened_by_name=actor.name,
    )
    session.add(cash)
    session.flush()
    return cash


def register_cash_movement(
    session: Session, entity_id: int, kind: str, amount: Decimal, notes: str, actor: Actor
) -> None:
    """Reforco (entra) ou retirada para a Tesouraria (sai), sempre com motivo."""
    if kind not in ("reinforcement", "handover"):
        raise CatalogError("Escolha reforço ou retirada.")
    why = clean_text(notes, 500, "Motivo")
    if not why:
        raise CatalogError("Indique o motivo.")
    _amount(amount, Decimal("0.01"))
    cash = lock_open_cash(session, entity_id)
    if kind == "handover" and amount > cash_totals(session, entity_id, [cash])[cash.id].expected:
        raise CatalogError("Não há esse dinheiro na gaveta.")
    session.add(BookstoreCashMovement(
        entity_id=entity_id, cash_session_id=cash.id, kind=kind, amount=amount, notes=why,
        created_by_user_id=actor.user_id, created_by_name=actor.name,
    ))
    session.flush()


def close_cash(
    session: Session, entity_id: int, number: int, seen_expected: Decimal, pieces: Mapping[int, int], notes: str,
    actor: Actor, delivered: Decimal = ZERO,
) -> BookstoreCashSession:
    """Fecha com a contagem por nota e moeda. seen_expected e o valor que a pessoa via quando contou.

    delivered vai para a Tesouraria e fica por confirmar; o resto fica na gaveta para a abertura seguinte.
    """
    why = clean_text(notes, 500, "Nota")
    if any(value not in DENOMINATIONS or not 0 <= count <= MAX_PIECES for value, count in pieces.items()):
        raise CatalogError("A contagem tem uma nota ou moeda que não existe.")
    cash = lock_open_cash(session, entity_id)
    if cash.number != number:
        raise CatalogError("Esta caixa já foi fechada.")
    expected = cash_totals(session, entity_id, [cash])[cash.id].expected
    if seen_expected != expected:
        raise CatalogError("Houve vendas ou movimentos enquanto contava. Confirme a gaveta outra vez.")
    counted = _amount(Decimal(sum(value * count for value, count in pieces.items())) / 100)
    if counted != expected and not why:
        raise CatalogError("Há uma diferença. Escreva uma nota antes de fechar.")
    if _amount(delivered) > counted:
        raise CatalogError("Não pode entregar mais do que contou na gaveta.")
    cash.status, cash.expected_amount, cash.counted_amount = "closed", expected, counted
    cash.count_details = {str(value): count for value, count in pieces.items() if count}
    cash.notes = why or None
    cash.closed_at = datetime.now(timezone.utc)
    cash.closed_by_user_id, cash.closed_by_name = actor.user_id, actor.name
    if delivered:
        session.add(BookstoreCashMovement(
            entity_id=entity_id, cash_session_id=cash.id, kind="closing_handover", amount=delivered,
            created_by_user_id=actor.user_id, created_by_name=actor.name,
        ))
    session.flush()
    return cash


__all__ = [
    "DENOMINATIONS", "CashTotals", "cash_day", "cash_totals", "close_cash", "current_cash", "is_later_payment",
    "is_stale", "last_counted", "list_cash", "list_cash_movements", "list_received_debts", "lock_open_cash", "open_cash",
    "register_cash_movement",
]
