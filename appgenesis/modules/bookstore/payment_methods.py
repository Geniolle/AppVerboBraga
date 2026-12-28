"""Formas de pagamento da Livraria. docs/specs/livraria-pos-v1.md

Nenhuma funcao faz commit. O credito entra na parte 6B: ate la nenhuma forma de pagamento o usa.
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
    """Cria as iniciais numa entidade que ainda nao tem nenhuma. Diz se criou."""
    if list_methods(session, entity_id):
        return False
    lock_entity(session, entity_id)
    if list_methods(session, entity_id):
        return False
    session.add_all([
        BookstorePaymentMethod(
            entity_id=entity_id, name=name, display_order=order, gives_change=drawer, goes_to_drawer=drawer
        )
        for order, (name, drawer) in enumerate(DEFAULT_METHODS, start=1)
    ])
    session.flush()
    return True


def save_method(
    session: Session, entity_id: int, name: str, order: str, is_cash: bool, is_active: bool = True,
    method_id: int | None = None,
) -> BookstorePaymentMethod:
    """Dinheiro da troco e entra na gaveta. O que ja foi vendido guarda a forma de pagamento desse dia."""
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
    row.gives_change = row.goes_to_drawer = is_cash
    session.flush()
    return row


def delete_method(session: Session, entity_id: int, method_id: int | None) -> None:
    lock_entity(session, entity_id)
    row = get_method(session, entity_id, method_id)
    delete_inactive(session, row, "Já há vendas com esta forma de pagamento. Fica nas inativas.")


__all__ = ["DEFAULT_METHODS", "delete_method", "ensure_methods", "get_method", "list_methods", "save_method"]
