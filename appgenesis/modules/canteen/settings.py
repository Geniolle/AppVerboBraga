"""Definicoes da Cantina. docs/specs/cantina-pos-v1.md

Uma linha por entidade. Sem linha valem os valores por omissao das colunas. Nenhuma funcao faz commit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session

from appgenesis.domains.modules.permissions import ModuleAccessGranted, resolve_module_access
from appgenesis.models import CanteenSettings, Entity
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, lock_entity
from appgenesis.modules.bookstore.settings import MAX_RECEIPT_TEXT, MAX_STORE_NAME, _receipt_text
from appgenesis.modules.menus import CANTEEN_MODULE_KEY


@dataclass(frozen=True)
class Settings:
    """discount_limit: ate quanto pode descontar quem vende. Acima disso, so quem tem Editar no Ponto de venda."""

    discount_limit: Decimal = Decimal("10")
    sell_without_stock: bool = True
    sellers_can_gift: bool = True
    target_margin: Decimal | None = None
    store_name: str = ""
    logo: str = ""
    receipt_header: str = ""
    receipt_footer: str = ""
    checkin: bool = True
    printing: bool = False


def read_settings(session: Session, entity_id: int) -> Settings:
    row = session.get(CanteenSettings, entity_id)
    if row is None:
        return Settings()
    return Settings(
        row.discount_limit_percent, row.allow_sale_without_stock, row.sellers_can_gift, row.target_margin_percent,
        row.store_name or "", row.logo_path or "", row.receipt_header or "", row.receipt_footer or "",
        row.checkin_enabled, row.receipt_printing,
    )


def store_identity(session: Session, entity_id: int) -> tuple[str, str]:
    """O nome e o logotipo da loja. O que nao esta preenchido e o da entidade."""
    own, entity = read_settings(session, entity_id), session.get(Entity, entity_id)
    return own.store_name or entity.name, own.logo or entity.logo_url or ""


def checkin_enabled(session: Session, entity_id: int) -> bool:
    access = resolve_module_access(session, entity_id, CANTEEN_MODULE_KEY)
    return isinstance(access, ModuleAccessGranted) and read_settings(session, entity_id).checkin


def _row_to_change(session: Session, entity_id: int) -> CanteenSettings:
    lock_entity(session, entity_id)
    row = session.get(CanteenSettings, entity_id)
    if row is None:
        row = CanteenSettings(entity_id=entity_id)
        session.add(row)
    return row


def save_logo(session: Session, entity_id: int, path: str | None) -> None:
    _row_to_change(session, entity_id).logo_path = path
    session.flush()


def _percent(value: str, highest: int, message: str) -> Decimal:
    clean = str(value or "").replace("%", "").strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,2})?", clean) or Decimal(clean) > highest:
        raise CatalogError(message)
    return Decimal(clean)


def save_settings(
    session: Session, entity_id: int, limit: str, header: str, footer: str, store_name: str,
    sell_without_stock: bool, sellers_can_gift: bool, margin: str, checkin: bool = True, printing: bool = False,
) -> None:
    discount = _percent(limit, 100, "O limite tem de ser uma percentagem de 0 a 100.")
    target = _percent(margin, 999, "A margem tem de ser uma percentagem de 0 a 999.") if str(margin).strip() else None
    name = clean_text(store_name, MAX_STORE_NAME, "Nome da loja")
    texts = _receipt_text(header, "Cabeçalho"), _receipt_text(footer, "Rodapé")
    row = _row_to_change(session, entity_id)
    row.discount_limit_percent, row.target_margin_percent, row.store_name = discount, target, name or None
    row.allow_sale_without_stock, row.sellers_can_gift = sell_without_stock, sellers_can_gift
    row.checkin_enabled, row.receipt_printing = checkin, printing
    row.receipt_header, row.receipt_footer = texts
    session.flush()


__all__ = [
    "MAX_RECEIPT_TEXT", "MAX_STORE_NAME", "Settings", "checkin_enabled", "read_settings", "save_logo", "save_settings",
    "store_identity",
]
