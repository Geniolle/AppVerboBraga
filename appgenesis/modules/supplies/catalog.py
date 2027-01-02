"""Produtos, listas e definicoes do modulo Mercadorias. docs/specs/mercadorias-v1.md

Nenhuma funcao faz commit. O stock nunca se grava aqui: so muda com um movimento (stock.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import Department, SuppliesList, SuppliesProduct, SuppliesSettings
from appgenesis.models.supplies import SUPPLIES_LIST_KINDS, SUPPLIES_ORIGINS
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, delete_inactive, lock_entity, sort_key

MAX_NAME = 160
MAX_WARNING_DAYS = 365


@dataclass(frozen=True)
class ProductInput:
    """O que vem do formulario, ainda em texto."""

    name: str = ""
    category_id: str = ""
    min_stock: str = ""
    is_active: bool = True


# ###################################################################################
# (1) VALIDACAO
# ###################################################################################
def _whole(value: str, label: str, highest: int) -> int:
    clean = str(value or "").strip() or "0"
    if not re.fullmatch(r"[0-9]{1,6}", clean) or int(clean) > highest:
        raise CatalogError(f"{label} tem de ser um número inteiro, de 0 a {highest}.")
    return int(clean)


def _name(value: str) -> str:
    clean = clean_text(value, MAX_NAME, "Nome")
    if not clean:
        raise CatalogError("Indique o nome.")
    return clean


# ###################################################################################
# (2) LEITURA
# ###################################################################################
def list_products(session: Session, entity_id: int) -> list[SuppliesProduct]:
    rows = session.scalars(select(SuppliesProduct).where(SuppliesProduct.entity_id == entity_id)).all()
    return sorted(rows, key=lambda row: (row.name_key, row.number))


def get_product(session: Session, entity_id: int, number: int) -> SuppliesProduct:
    row = session.scalar(select(SuppliesProduct).where(
        SuppliesProduct.entity_id == entity_id, SuppliesProduct.number == number))
    if row is None:
        raise CatalogError("Este registo já não existe.")
    return row


def list_items(session: Session, entity_id: int, kind: str | None = None) -> list[SuppliesList]:
    query = select(SuppliesList).where(SuppliesList.entity_id == entity_id)
    if kind is not None:
        query = query.where(SuppliesList.kind == kind)
    return sorted(session.scalars(query).all(), key=lambda row: sort_key(row.name))


def get_item(session: Session, entity_id: int, kind: str, item_id: int) -> SuppliesList:
    row = session.scalar(select(SuppliesList).where(
        SuppliesList.entity_id == entity_id, SuppliesList.kind == kind, SuppliesList.id == item_id))
    if row is None:
        raise CatalogError("Este registo já não existe.")
    return row


def choose_item(
    session: Session, entity_id: int, kind: str, value: str, message: str, current_id: int | None = None
) -> int:
    """O id escolhido numa lista. Um valor inativo so se mantem em quem ja o tinha."""
    clean = str(value or "").strip()
    row = session.scalar(select(SuppliesList).where(
        SuppliesList.entity_id == entity_id, SuppliesList.kind == kind, SuppliesList.id == int(clean),
    )) if re.fullmatch(r"[0-9]{1,9}", clean) else None
    if row is None or not (row.is_active or row.id == current_id):
        raise CatalogError(message)
    return row.id


def expiry_warning_days(session: Session, entity_id: int) -> int:
    row = session.get(SuppliesSettings, entity_id)
    return 30 if row is None else row.expiry_warning_days


@dataclass(frozen=True)
class ScanDefaults:
    """Com que comeca um registo no Scanner. None: a pessoa escolhe."""

    origin: str = "donation"
    reason_id: int | None = None
    department_id: int | None = None


def scan_defaults(session: Session, entity_id: int) -> ScanDefaults:
    """So valores que ainda se podem escolher: um motivo ou departamento inativo conta como vazio."""
    row = session.get(SuppliesSettings, entity_id)
    if row is None:
        return ScanDefaults()
    reason = session.scalar(select(SuppliesList.id).where(
        SuppliesList.entity_id == entity_id, SuppliesList.kind == "exit_reason", SuppliesList.is_active.is_(True),
        SuppliesList.id == row.scan_reason_id))
    department = session.scalar(select(Department.id).where(
        Department.entity_id == entity_id, Department.is_active.is_(True), Department.id == row.scan_department_id))
    return ScanDefaults(row.scan_origin, reason, department)


# ###################################################################################
# (3) GRAVACAO
# ###################################################################################
def save_product(session: Session, entity_id: int, data: ProductInput, number: int | None = None) -> SuppliesProduct:
    """Cria (sem numero) ou altera."""
    name = _name(data.name)
    name_key = sort_key(name)
    min_stock = _whole(data.min_stock, "O stock mínimo", 999999)
    lock_entity(session, entity_id)
    row = get_product(session, entity_id, number) if number is not None else None
    if row is not None:
        session.refresh(row)
    category_id = choose_item(
        session, entity_id, "category", data.category_id, "Escolha a categoria.", row.category_id if row else None)
    other = session.scalar(select(SuppliesProduct).where(
        SuppliesProduct.entity_id == entity_id, SuppliesProduct.name_key == name_key))
    if other is not None and other is not row:
        raise CatalogError(f"{other.name} já existe{'' if other.is_active else ' nos inativos'}.")
    if row is not None and not data.is_active and row.stock_quantity:
        raise CatalogError(f"{row.name} ainda tem {row.stock_quantity} em stock. Só se inativa com stock zero.")
    if row is None:
        last = session.scalar(select(func.max(SuppliesProduct.number)).where(SuppliesProduct.entity_id == entity_id))
        row = SuppliesProduct(entity_id=entity_id, number=(last or 0) + 1)
        session.add(row)
    row.name, row.name_key, row.category_id = name, name_key, category_id
    row.min_stock, row.is_active = min_stock, data.is_active
    session.flush()
    return row


def save_item(
    session: Session, entity_id: int, kind: str, name: str, is_active: bool = True, item_id: int | None = None
) -> SuppliesList:
    """Cria (sem id) ou altera uma categoria ou um motivo de saida."""
    if kind not in SUPPLIES_LIST_KINDS:
        raise CatalogError("Lista desconhecida.")
    clean = _name(name)
    lock_entity(session, entity_id)
    row = get_item(session, entity_id, kind, item_id) if item_id is not None else None
    for other in list_items(session, entity_id, kind):
        if other.id != item_id and sort_key(other.name) == sort_key(clean):
            raise CatalogError(f"{other.name} já existe{'' if other.is_active else ' nos inativos'}.")
    if row is None:
        row = SuppliesList(entity_id=entity_id, kind=kind)
        session.add(row)
    row.name, row.is_active = clean, is_active
    session.flush()
    return row


def choose_department(session: Session, entity_id: int, value: str) -> int:
    clean = str(value or "").strip()
    found = session.scalar(select(Department.id).where(
        Department.entity_id == entity_id, Department.is_active.is_(True), Department.id == int(clean),
    )) if re.fullmatch(r"[0-9]{1,9}", clean) else None
    if found is None:
        raise CatalogError("Escolha o departamento.")
    return found


def save_settings(
    session: Session, entity_id: int, warning_days: str, origin: str = "donation", reason_id: str = "",
    department_id: str = "",
) -> None:
    if not str(warning_days or "").strip():
        raise CatalogError("Indique os dias de aviso.")
    days = _whole(warning_days, "Os dias de aviso", MAX_WARNING_DAYS)
    if origin not in SUPPLIES_ORIGINS:
        raise CatalogError("Escolha se foi compra ou doação.")
    lock_entity(session, entity_id)
    reason = choose_item(session, entity_id, "exit_reason", reason_id, "Escolha o motivo.") if reason_id else None
    department = choose_department(session, entity_id, department_id) if department_id else None
    row = session.get(SuppliesSettings, entity_id)
    if row is None:
        row = SuppliesSettings(entity_id=entity_id)
        session.add(row)
    row.expiry_warning_days = days
    row.scan_origin, row.scan_reason_id, row.scan_department_id = origin, reason, department
    session.flush()


# ###################################################################################
# (4) ELIMINACAO
# ###################################################################################
def delete_product(session: Session, entity_id: int, number: int) -> str:
    """Devolve a foto que deixou de ter dono, para apagar depois do commit."""
    lock_entity(session, entity_id)
    row = get_product(session, entity_id, number)
    image_path = row.image_path or ""
    delete_inactive(session, row, "Este produto já tem movimentos. Fica nos inativos.")
    return image_path


def delete_item(session: Session, entity_id: int, kind: str, item_id: int) -> None:
    lock_entity(session, entity_id)
    delete_inactive(
        session, get_item(session, entity_id, kind, item_id), "Há registos com este valor. Fica nos inativos.")


__all__ = [
    "MAX_NAME", "MAX_WARNING_DAYS", "CatalogError", "ProductInput", "ScanDefaults", "choose_department",
    "choose_item", "delete_item", "delete_product", "expiry_warning_days", "get_item", "get_product", "list_items",
    "list_products", "save_item", "save_product", "save_settings", "scan_defaults",
]
