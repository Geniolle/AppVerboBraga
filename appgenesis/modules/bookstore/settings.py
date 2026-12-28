"""Definicoes da Livraria. docs/specs/livraria-pos-v1.md

Uma linha por entidade. Sem linha valem os valores por omissao das colunas. Nenhuma funcao faz commit.
"""

from __future__ import annotations

import re
from decimal import Decimal

from sqlalchemy.orm import Session

from appgenesis.models import BookstoreSettings
from appgenesis.modules.bookstore.catalog import CatalogError, lock_entity

DEFAULT_DISCOUNT_LIMIT = BookstoreSettings.__table__.c.discount_limit_percent.default.arg


def discount_limit(session: Session, entity_id: int) -> Decimal:
    """Ate quanto pode descontar quem vende. Acima disso, so quem tem Editar no Ponto de venda."""
    row = session.get(BookstoreSettings, entity_id)
    return row.discount_limit_percent if row else DEFAULT_DISCOUNT_LIMIT


def allows_sale_without_stock(session: Session, entity_id: int) -> bool:
    row = session.get(BookstoreSettings, entity_id)
    return bool(row and row.allow_sale_without_stock)


def save_discount_limit(session: Session, entity_id: int, value: str) -> None:
    clean = str(value or "").replace("%", "").strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,2})?", clean) or Decimal(clean) > 100:
        raise CatalogError("O limite tem de ser uma percentagem de 0 a 100.")
    lock_entity(session, entity_id)
    row = session.get(BookstoreSettings, entity_id)
    if row is None:
        row = BookstoreSettings(entity_id=entity_id)
        session.add(row)
    row.discount_limit_percent = Decimal(clean)
    session.flush()


__all__ = ["allows_sale_without_stock", "discount_limit", "save_discount_limit"]
