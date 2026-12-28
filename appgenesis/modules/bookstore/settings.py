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
MAX_RECEIPT_TEXT = 300


def discount_limit(session: Session, entity_id: int) -> Decimal:
    """Ate quanto pode descontar quem vende. Acima disso, so quem tem Editar no Ponto de venda."""
    row = session.get(BookstoreSettings, entity_id)
    return row.discount_limit_percent if row else DEFAULT_DISCOUNT_LIMIT


def allows_sale_without_stock(session: Session, entity_id: int) -> bool:
    row = session.get(BookstoreSettings, entity_id)
    return bool(row and row.allow_sale_without_stock)


def receipt_texts(session: Session, entity_id: int) -> tuple[str, str]:
    """O cabecalho e o rodape do comprovativo."""
    row = session.get(BookstoreSettings, entity_id)
    return (row.receipt_header or "", row.receipt_footer or "") if row else ("", "")


def _receipt_text(value: str, label: str) -> str | None:
    """Ao contrario de clean_text, mantem as linhas."""
    clean = "\n".join(" ".join(line.split()) for line in str(value or "").splitlines()).strip()
    if len(clean) > MAX_RECEIPT_TEXT:
        raise CatalogError(f"{label}: no máximo {MAX_RECEIPT_TEXT} caracteres.")
    return clean or None


def save_settings(session: Session, entity_id: int, limit: str, header: str, footer: str) -> None:
    clean = str(limit or "").replace("%", "").strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,2})?", clean) or Decimal(clean) > 100:
        raise CatalogError("O limite tem de ser uma percentagem de 0 a 100.")
    texts = _receipt_text(header, "Cabeçalho"), _receipt_text(footer, "Rodapé")
    lock_entity(session, entity_id)
    row = session.get(BookstoreSettings, entity_id)
    if row is None:
        row = BookstoreSettings(entity_id=entity_id)
        session.add(row)
    row.discount_limit_percent = Decimal(clean)
    row.receipt_header, row.receipt_footer = texts
    session.flush()


__all__ = ["MAX_RECEIPT_TEXT", "allows_sale_without_stock", "discount_limit", "receipt_texts", "save_settings"]
