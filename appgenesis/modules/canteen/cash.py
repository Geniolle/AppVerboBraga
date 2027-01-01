"""Caixa da Cantina: abrir, reforcar, retirar, pagar compras e fechar. docs/specs/cantina-pos-v1.md

Nenhuma funcao faz commit. Todas bloqueiam a entidade: uma venda e um fecho nunca se cruzam.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, aliased

from appgenesis.models import (
    CanteenCashMovement, CanteenCashSession, CanteenSale, CanteenSaleLine, CanteenSalePayment,
)
from appgenesis.modules.bookstore.cash import DENOMINATIONS, MAX_AMOUNT, MAX_PIECES, ZERO, cash_day, is_stale
from appgenesis.modules.bookstore.cash import CashTotals as BaseTotals
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, lock_entity
from appgenesis.modules.bookstore.stock import Actor

MOVEMENT_KINDS = ("reinforcement", "handover", "expense")


@dataclass
class CashTotals(BaseTotals):
    """As contas da Livraria, mais o que a Cantina tem a seu: compras pagas da gaveta e ofertas."""

    gifts: int = 0

    @property
    def expected(self) -> Decimal:
        return super().expected - self.movements.get("expense", ZERO)


# ###################################################################################
# (1) LEITURA
# ###################################################################################
def current_cash(session: Session, entity_id: int) -> CanteenCashSession | None:
    return session.scalar(
        select(CanteenCashSession)
        .where(CanteenCashSession.entity_id == entity_id, CanteenCashSession.status == "open")
        .execution_options(populate_existing=True)
    )


def list_cash(session: Session, entity_id: int) -> list[CanteenCashSession]:
    return list(session.scalars(
        select(CanteenCashSession).where(CanteenCashSession.entity_id == entity_id)
        .order_by(CanteenCashSession.number.desc())
    ))


def last_counted(session: Session, entity_id: int) -> Decimal:
    """O dinheiro que ficou na gaveta no ultimo fecho, ja sem o que se entregou: a sugestao para abrir."""
    cash = session.scalar(
        select(CanteenCashSession)
        .where(CanteenCashSession.entity_id == entity_id, CanteenCashSession.status == "closed")
        .order_by(CanteenCashSession.number.desc()).limit(1)
    )
    if cash is None:
        return ZERO
    delivered = session.scalar(
        select(func.sum(CanteenCashMovement.amount)).where(
            CanteenCashMovement.entity_id == entity_id, CanteenCashMovement.cash_session_id == cash.id,
            CanteenCashMovement.kind == "closing_handover",
        )
    )
    return cash.counted_amount - (delivered or ZERO)


def list_cash_movements(session: Session, cash: CanteenCashSession) -> list[CanteenCashMovement]:
    return list(session.scalars(
        select(CanteenCashMovement)
        .where(CanteenCashMovement.entity_id == cash.entity_id, CanteenCashMovement.cash_session_id == cash.id)
        .order_by(CanteenCashMovement.id)
    ))


def is_later_payment():
    """Um pagamento feito depois do credito da mesma venda: uma divida recebida."""
    credit = aliased(CanteenSalePayment)
    first = (
        select(func.min(credit.id)).where(
            credit.entity_id == CanteenSalePayment.entity_id, credit.sale_id == CanteenSalePayment.sale_id,
            credit.is_credit.is_(True),
        )
        .correlate(CanteenSalePayment).scalar_subquery()
    )
    return CanteenSalePayment.id > first


def list_received_debts(session: Session, cash: CanteenCashSession) -> list[tuple[CanteenSalePayment, int]]:
    """As dividas recebidas nesta caixa, com o numero da venda."""
    payment = CanteenSalePayment
    return [(row, number) for row, number in session.execute(
        select(payment, CanteenSale.number).join(CanteenSale, CanteenSale.id == payment.sale_id)
        .where(payment.entity_id == cash.entity_id, payment.cash_session_id == cash.id, is_later_payment())
        .order_by(payment.id)
    )]


def cash_totals(session: Session, entity_id: int, rows: list[CanteenCashSession]) -> dict[int, CashTotals]:
    """As contas de cada caixa, por id."""
    totals = {row.id: CashTotals(opening=row.opening_amount) for row in rows}
    payment, sale, line, movement = (
        CanteenSalePayment, CanteenSale, CanteenSaleLine, CanteenCashMovement,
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
        here = (sale.entity_id == entity_id, sale.kind == "sale", cash_column.in_(totals))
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
    # As ofertas nao sao vendas: contam-se a parte, sem as anuladas.
    for cash_id, count in session.execute(
        select(sale.cash_session_id, func.count())
        .where(sale.entity_id == entity_id, sale.kind == "gift", sale.status == "completed",
               sale.cash_session_id.in_(totals))
        .group_by(sale.cash_session_id)
    ):
        totals[cash_id].gifts = count
    return totals


# ###################################################################################
# (2) GRAVACAO
# ###################################################################################
def lock_open_cash(session: Session, entity_id: int) -> CanteenCashSession:
    lock_entity(session, entity_id)
    cash = current_cash(session, entity_id)
    if cash is None:
        raise CatalogError("A caixa está fechada. Abra a caixa primeiro.")
    return cash


def _amount(value: Decimal, minimum: Decimal = ZERO) -> Decimal:
    if not minimum <= value <= MAX_AMOUNT:
        raise CatalogError("Indique um valor válido.")
    return value


def open_cash(session: Session, entity_id: int, opening: Decimal, actor: Actor) -> CanteenCashSession:
    lock_entity(session, entity_id)
    other = current_cash(session, entity_id)
    if other is not None:
        raise CatalogError(f"A caixa já está aberta, por {other.opened_by_name}.")
    last = session.scalar(
        select(func.max(CanteenCashSession.number)).where(CanteenCashSession.entity_id == entity_id)
    )
    cash = CanteenCashSession(
        entity_id=entity_id, number=(last or 0) + 1, opening_amount=_amount(opening),
        opened_by_user_id=actor.user_id, opened_by_name=actor.name,
    )
    session.add(cash)
    session.flush()
    return cash


def register_cash_movement(
    session: Session, entity_id: int, kind: str, amount: Decimal, notes: str, actor: Actor
) -> None:
    """Reforco (entra), retirada para a Tesouraria ou compra paga da gaveta (saem), sempre com motivo."""
    if kind not in MOVEMENT_KINDS:
        raise CatalogError("Escolha reforço, retirada ou compra.")
    why = clean_text(notes, 500, "Motivo")
    if not why:
        raise CatalogError("Indique o motivo.")
    _amount(amount, Decimal("0.01"))
    cash = lock_open_cash(session, entity_id)
    if kind != "reinforcement" and amount > cash_totals(session, entity_id, [cash])[cash.id].expected:
        raise CatalogError("Não há esse dinheiro na gaveta.")
    session.add(CanteenCashMovement(
        entity_id=entity_id, cash_session_id=cash.id, kind=kind, amount=amount, notes=why,
        created_by_user_id=actor.user_id, created_by_name=actor.name,
    ))
    session.flush()


def close_cash(
    session: Session, entity_id: int, number: int, seen_expected: Decimal, pieces: Mapping[int, int], notes: str,
    actor: Actor, delivered: Decimal = ZERO,
) -> CanteenCashSession:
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
        session.add(CanteenCashMovement(
            entity_id=entity_id, cash_session_id=cash.id, kind="closing_handover", amount=delivered,
            created_by_user_id=actor.user_id, created_by_name=actor.name,
        ))
    session.flush()
    return cash


__all__ = [
    "DENOMINATIONS", "MAX_AMOUNT", "CashTotals", "cash_day", "cash_totals", "close_cash", "current_cash", "is_later_payment",
    "is_stale", "last_counted", "list_cash", "list_cash_movements", "list_received_debts", "lock_open_cash", "open_cash",
    "register_cash_movement",
]
