"""Formas de pagamento da Livraria. docs/specs/livraria-pos-v1.md

Nenhuma funcao faz commit. Cada entidade tem uma so forma de pagamento a credito, criada aqui: muda-se o nome e a ordem,
e inativa-la impede vender a credito.
"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import BookstorePaymentMethod
from appgenesis.modules.bookstore.catalog import (
    CatalogError, clean_text, delete_inactive, lock_entity, sort_key,
)

# Nome inicial e se entra na gaveta. Depois mudam-se no menu Caixa.
DEFAULT_METHODS = (("Dinheiro", True), ("Cartão", False), ("MB WAY", False))
# O segundo nome serve se a entidade ja tiver uma forma de pagamento com o primeiro.
CREDIT_NAMES = ("Crédito", "Pagar depois", "Venda a crédito")


# ###################################################################################
# (1) LEITURA
# ###################################################################################
def list_methods(session: Session, entity_id: int) -> list[BookstorePaymentMethod]:
    rows = session.scalars(select(BookstorePaymentMethod).where(BookstorePaymentMethod.entity_id == entity_id)).all()
    return sorted(rows, key=lambda row: (row.display_order, sort_key(row.name)))


def get_method(session: Session, entity_id: int, method_id: int | None) -> BookstorePaymentMethod:
    row = session.scalar(
        select(BookstorePaymentMethod).where(
            BookstorePaymentMethod.entity_id == entity_id, BookstorePaymentMethod.id == method_id
        )
    )
    if row is None:
        raise CatalogError("Esta forma de pagamento já não existe.")
    return row


# ###################################################################################
# (2) GRAVACAO
# ###################################################################################
def ensure_methods(session: Session, entity_id: int) -> bool:
    """Cria as iniciais numa entidade que ainda nao tem nenhuma, e o credito em quem ainda nao o tem. Diz se criou."""
    if any(row.is_credit for row in list_methods(session, entity_id)):
        return False
    lock_entity(session, entity_id)
    rows = list_methods(session, entity_id)
    if any(row.is_credit for row in rows):
        return False
    if not rows:
        rows = [
            BookstorePaymentMethod(
                entity_id=entity_id, name=name, display_order=order, gives_change=drawer, goes_to_drawer=drawer
            )
            for order, (name, drawer) in enumerate(DEFAULT_METHODS, start=1)
        ]
        session.add_all(rows)
    used = {row.name.casefold() for row in rows}
    session.add(BookstorePaymentMethod(
        entity_id=entity_id, name=next(name for name in CREDIT_NAMES if name.casefold() not in used), is_credit=True,
        display_order=min(max(row.display_order for row in rows) + 1, 9999),
    ))
    session.flush()
    return True


def save_method(
    session: Session, entity_id: int, name: str, order: str, is_cash: bool, is_active: bool = True,
    method_id: int | None = None,
) -> BookstorePaymentMethod:
    """Dinheiro da troco e entra na gaveta; o credito nunca. O que ja foi vendido guarda a forma de pagamento desse dia."""
    clean = clean_text(name, 80, "Nome")
    if not clean:
        raise CatalogError("Indique o nome.")
    position = str(order or "").strip() or "0"
    if not re.fullmatch(r"[0-9]{1,4}", position):
        raise CatalogError("A ordem tem de ser um número inteiro, de 0 a 9999.")
    lock_entity(session, entity_id)
    row = get_method(session, entity_id, method_id) if method_id is not None else None
    for other in list_methods(session, entity_id):
        if other.id != method_id and other.name.casefold() == clean.casefold():
            state = "" if other.is_active else " nos inativos"
            raise CatalogError(f"{other.name} já existe{state}.")
    if row is None:
        row = BookstorePaymentMethod(entity_id=entity_id)
        session.add(row)
    row.name, row.display_order, row.is_active = clean, int(position), is_active
    row.gives_change = row.goes_to_drawer = is_cash and not row.is_credit
    session.flush()
    return row


def delete_method(session: Session, entity_id: int, method_id: int | None) -> None:
    lock_entity(session, entity_id)
    row = get_method(session, entity_id, method_id)
    if row.is_credit:
        raise CatalogError("O crédito não se elimina. Inativo, já não se vende a crédito.")
    delete_inactive(session, row, "Já há vendas com esta forma de pagamento. Fica nas inativas.")


__all__ = ["DEFAULT_METHODS", "delete_method", "ensure_methods", "get_method", "list_methods", "save_method"]
