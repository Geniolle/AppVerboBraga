"""Definicoes da Livraria. docs/specs/livraria-pos-v1.md

Uma linha por entidade. Sem linha valem os valores por omissao das colunas. Nenhuma funcao faz commit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from appgenesis.models import BookstoreSettings, Entity
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, lock_entity

DEFAULT_DISCOUNT_LIMIT = BookstoreSettings.__table__.c.discount_limit_percent.default.arg
MAX_RECEIPT_TEXT = 300
MAX_STORE_NAME = 80


def discount_limit(session: Session, entity_id: int) -> Decimal:
    """Ate quanto pode descontar quem vende. Acima disso, so quem tem Editar no Ponto de venda."""
    row = session.get(BookstoreSettings, entity_id)
    return row.discount_limit_percent if row else DEFAULT_DISCOUNT_LIMIT


def allows_sale_without_stock(session: Session, entity_id: int) -> bool:
    row = session.get(BookstoreSettings, entity_id)
    return bool(row and row.allow_sale_without_stock)


def store_identity(session: Session, entity_id: int) -> tuple[str, str]:
    """O nome e o logotipo da loja. O que nao esta preenchido e o da entidade."""
    row, entity = session.get(BookstoreSettings, entity_id), session.get(Entity, entity_id)
    return (row and row.store_name) or entity.name, (row and row.logo_path) or entity.logo_url or ""


def own_identity(session: Session, entity_id: int) -> tuple[str, str]:
    """So o que foi preenchido nas definicoes."""
    row = session.get(BookstoreSettings, entity_id)
    return (row.store_name or "", row.logo_path or "") if row else ("", "")


def save_logo(session: Session, entity_id: int, path: str | None) -> None:
    _row_to_change(session, entity_id).logo_path = path
    session.flush()


def receipt_texts(session: Session, entity_id: int) -> tuple[str, str]:
    """O cabecalho e o rodape do comprovativo."""
    row = session.get(BookstoreSettings, entity_id)
    return (row.receipt_header or "", row.receipt_footer or "") if row else ("", "")


def prints_receipts(session: Session, entity_id: int) -> bool:
    row = session.get(BookstoreSettings, entity_id)
    return bool(row and row.receipt_printing)


def _receipt_text(value: str, label: str) -> str | None:
    """Ao contrario de clean_text, mantem as linhas."""
    clean = "\n".join(" ".join(line.split()) for line in str(value or "").splitlines()).strip()
    if len(clean) > MAX_RECEIPT_TEXT:
        raise CatalogError(f"{label}: no máximo {MAX_RECEIPT_TEXT} caracteres.")
    return clean or None


def _row_to_change(session: Session, entity_id: int) -> BookstoreSettings:
    lock_entity(session, entity_id)
    row = session.get(BookstoreSettings, entity_id)
    if row is None:
        row = BookstoreSettings(entity_id=entity_id)
        session.add(row)
    return row


def save_settings(
    session: Session, entity_id: int, limit: str, header: str, footer: str, store_name: str,
    printing: bool = False,
) -> None:
    clean = str(limit or "").replace("%", "").strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,2})?", clean) or Decimal(clean) > 100:
        raise CatalogError("O limite tem de ser uma percentagem de 0 a 100.")
    name = clean_text(store_name, MAX_STORE_NAME, "Nome da loja")
    texts = _receipt_text(header, "Cabeçalho"), _receipt_text(footer, "Rodapé")
    row = _row_to_change(session, entity_id)
    row.discount_limit_percent, row.store_name = Decimal(clean), name or None
    row.receipt_header, row.receipt_footer = texts
    row.receipt_printing = printing
    session.flush()


# ###################################################################################
# (1) PONTOS E VOUCHERS: docs/specs/livraria-pontos-v1.md
# ###################################################################################
@dataclass(frozen=True)
class PointsRules:
    enabled: bool
    per_euro: int
    voucher_points: int
    voucher_value: Decimal
    voucher_minimum: Decimal
    voucher_days: int
    per_book: int = 0


def points_rules(session: Session, entity_id: int) -> PointsRules:
    row = session.get(BookstoreSettings, entity_id)

    def value(name: str) -> Any:
        return getattr(row, name) if row else BookstoreSettings.__table__.c[name].default.arg

    return PointsRules(
        value("points_enabled"), value("points_per_euro"), value("voucher_points"), value("voucher_value"),
        value("voucher_minimum"), value("voucher_days"), value("points_per_book"),
    )


def _whole(value: str, label: str, highest: int, lowest: int = 1) -> int:
    clean = str(value or "").strip()
    if not re.fullmatch(r"[0-9]{1,6}", clean) or not lowest <= int(clean) <= highest:
        raise CatalogError(f"{label}: indique um número inteiro de {lowest} a {highest}.")
    return int(clean)


def _money(value: str, label: str) -> Decimal:
    clean = str(value or "").replace("€", "").strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,2})?", clean) or Decimal(clean) <= 0:
        raise CatalogError(f"{label}: indique um valor em euros.")
    return Decimal(clean)


def save_points(
    session: Session, entity_id: int, enabled: bool, per_euro: str, voucher_points: str, voucher_value: str,
    voucher_minimum: str, voucher_days: str, per_book: str = "0",
) -> None:
    """So vale para as vendas e os vouchers seguintes. Os pontos por euro e por livro somam-se; zero nao conta."""
    rules = PointsRules(
        enabled, _whole(per_euro, "Pontos por euro", 1000, 0), _whole(voucher_points, "Pontos por voucher", 100000),
        _money(voucher_value, "Valor do voucher"), _money(voucher_minimum, "Compra mínima"),
        _whole(voucher_days, "Validade do voucher", 3650), _whole(per_book, "Pontos por livro", 1000, 0),
    )
    if not rules.per_euro and not rules.per_book:
        raise CatalogError("Indique pontos por euro, por livro ou pelos dois.")
    if rules.voucher_minimum <= rules.voucher_value:
        raise CatalogError("A compra mínima tem de ser maior do que o valor do voucher.")
    row = _row_to_change(session, entity_id)
    row.points_enabled, row.points_per_euro, row.voucher_points = rules.enabled, rules.per_euro, rules.voucher_points
    row.voucher_value, row.voucher_minimum = rules.voucher_value, rules.voucher_minimum
    row.voucher_days, row.points_per_book = rules.voucher_days, rules.per_book
    session.flush()


__all__ = [
    "MAX_RECEIPT_TEXT", "MAX_STORE_NAME", "PointsRules", "allows_sale_without_stock", "discount_limit", "own_identity",
    "points_rules", "prints_receipts", "receipt_texts", "save_logo", "save_points", "save_settings", "store_identity",
]
