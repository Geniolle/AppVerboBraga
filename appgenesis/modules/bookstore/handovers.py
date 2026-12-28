"""Entregas de dinheiro a Tesouraria: ficam por confirmar ate outra pessoa escrever o que recebeu.

Nenhuma funcao faz commit. docs/specs/livraria-pos-v1.md
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import HANDOVER_KINDS, BookstoreCashMovement, BookstoreCashSession
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, lock_entity, parse_price
from appgenesis.modules.bookstore.stock import Actor


def _handovers(entity_id: int):
    return (BookstoreCashMovement.entity_id == entity_id, BookstoreCashMovement.kind.in_(HANDOVER_KINDS))


def list_handovers(session: Session, entity_id: int) -> list[tuple[BookstoreCashMovement, int]]:
    """As entregas, da mais recente para a mais antiga, com o numero da caixa."""
    return [(row, number) for row, number in session.execute(
        select(BookstoreCashMovement, BookstoreCashSession.number)
        .join(BookstoreCashSession, BookstoreCashSession.id == BookstoreCashMovement.cash_session_id)
        .where(*_handovers(entity_id)).order_by(BookstoreCashMovement.id.desc())
    )]


def count_pending(session: Session, entity_id: int) -> int:
    return session.scalar(
        select(func.count()).select_from(BookstoreCashMovement)
        .where(*_handovers(entity_id), BookstoreCashMovement.received_at.is_(None))
    )


def confirm_handover(
    session: Session, entity_id: int, handover_id: int, received: str, notes: str, actor: Actor
) -> BookstoreCashMovement:
    """Escreve o valor recebido. Nao se desfaz, e quem entregou nunca confirma."""
    lock_entity(session, entity_id)
    row = session.scalar(
        select(BookstoreCashMovement).where(*_handovers(entity_id), BookstoreCashMovement.id == handover_id)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise CatalogError("Esta entrega já não existe.")
    if row.received_at is not None:
        raise CatalogError(f"Esta entrega já foi confirmada por {row.received_by_name}.")
    if row.created_by_user_id == actor.user_id:
        raise CatalogError("Quem entregou o dinheiro não pode confirmar. Tem de ser outra pessoa.")
    amount, why = parse_price(received, "o valor recebido"), clean_text(notes, 500, "Nota")
    if amount != row.amount and not why:
        raise CatalogError("O valor recebido é diferente do entregue. Escreva uma nota.")
    row.received_amount, row.received_notes = amount, why or None
    row.received_at = datetime.now(timezone.utc)
    row.received_by_user_id, row.received_by_name = actor.user_id, actor.name
    session.flush()
    return row


__all__ = ["confirm_handover", "count_pending", "list_handovers"]
