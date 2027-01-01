"""Avisos das Mercadorias no Home e no sino: stock abaixo do minimo e validade. docs/specs/mercadorias-v1.md

So leitura. Calculam-se em cada pagina: um aviso desaparece sozinho quando a situacao se resolve.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import SuppliesDocument, SuppliesMovement, SuppliesProduct
from appgenesis.modules.menus import MODULE_MENUS, SUPPLIES_MODULE_KEY
from appgenesis.modules.supplies.catalog import expiry_warning_days
from appgenesis.modules.supplies.reports import below_minimum
from appgenesis.modules.supplies.stock import today
from appgenesis.services.access_actions import ACTION_EDITAR
from appgenesis.services.access_filter import can_act_on_menu_v1
from appgenesis.domains.modules.permissions import ModuleAccessGranted, resolve_module_access

MENU_KEY = "mercadorias_movimentos"


# ###################################################################################
# (1) VALIDADE DO QUE ESTA EM STOCK
# ###################################################################################
def remaining_lots(movements: Iterable[tuple[int, date | None]]) -> dict[date | None, int]:
    """O que sobra de cada validade, com os movimentos por ordem de data. Sai primeiro o que expira primeiro.

    E uma aproximacao: nao se regista que unidade saiu. O que nao tem validade sai no fim.
    """
    lots: dict[date | None, int] = defaultdict(int)
    missing = 0  # saidas antes da entrada que as cobre, quando a entrada foi anulada e registada de novo
    for quantity, expires_on in movements:
        if quantity > 0:
            used = min(quantity, missing)
            missing -= used
            lots[expires_on] += quantity - used
            continue
        wanted = -quantity
        for day in sorted(lots, key=lambda day: (day is None, day or date.max)):
            used = min(lots[day], wanted)
            lots[day] -= used
            wanted -= used
        missing += wanted
    return {day: quantity for day, quantity in lots.items() if quantity}


def expiring_products(session: Session, entity_id: int) -> list[tuple[SuppliesProduct, date, int]]:
    """(produto, validade mais proxima, unidades ate ao limite do aviso), o mais urgente primeiro."""
    limit = today() + timedelta(days=expiry_warning_days(session, entity_id))
    product, movement, document = SuppliesProduct, SuppliesMovement, SuppliesDocument
    valid = (movement.entity_id == entity_id, document.voided_at.is_(None))
    near = (
        select(movement.product_id).join(document, document.id == movement.document_id)
        .where(*valid, movement.expires_on <= limit)
    )
    products = {
        row.id: row for row in session.scalars(
            select(product).where(product.entity_id == entity_id, product.stock_quantity > 0, product.id.in_(near)))
    }
    history: dict[int, list[tuple[int, date | None]]] = defaultdict(list)
    if products:
        for product_id, quantity, expires_on in session.execute(
            select(movement.product_id, movement.quantity, movement.expires_on)
            .join(document, document.id == movement.document_id)
            .where(*valid, movement.product_id.in_(products))
            .order_by(document.occurred_on, movement.id)
        ):
            history[product_id].append((quantity, expires_on))
    found = []
    for product_id, rows in history.items():
        lots = {day: left for day, left in remaining_lots(rows).items() if day is not None and day <= limit}
        if lots:
            found.append((products[product_id], min(lots), sum(lots.values())))
    return sorted(found, key=lambda item: (item[1], item[0].name_key))


# ###################################################################################
# (2) CARTOES DO HOME E DO SINO
# ###################################################################################
def _units(quantity: int) -> str:
    return f"{quantity} unidade{'' if quantity == 1 else 's'}"


def supplies_alert_blocks_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, sidebar_menu_settings: list[dict[str, Any]],
    visible_menu_keys: Any,
) -> list[dict[str, Any]]:
    """So para quem tem Editar em Movimentos, com o modulo ativo na entidade."""
    if entity_id is None or user_id is None or MENU_KEY not in set(visible_menu_keys or []):
        return []
    if not isinstance(resolve_module_access(session, entity_id, SUPPLIES_MODULE_KEY), ModuleAccessGranted):
        return []
    if not can_act_on_menu_v1(
        session, user_id=user_id, entity_id=entity_id, menu_key=MENU_KEY, action=ACTION_EDITAR
    ):
        return []
    now = today()
    alerts = [
        ("Stock abaixo do mínimo", "entradas", [
            (row, f"{row.name}: {row.stock_quantity} em stock, mínimo {row.min_stock}")
            for row in below_minimum(session, entity_id)
        ]),
        ("Validade dos produtos", "saidas", [
            (row, f"{row.name}: {_units(left)}, {'expirou' if day < now else 'expira'} a {day:%d/%m/%Y}")
            for row, day, left in expiring_products(session, entity_id)
        ]),
    ]
    item = next((row for row in sidebar_menu_settings if row.get("key") == MENU_KEY), {})
    return [
        {
            "menu_key": MENU_KEY, "label": title, "title": title, "own": False, "module_alert": True, "columns": [],
            "href": f"{MODULE_MENUS[MENU_KEY].route}?tab={tab}",
            "icon_key": (item.get("menu_config") or {}).get("sidebar_icon") or "",
            "rows": [
                {"record_id": f"{tab}-{row.number}", "section_key": "", "about": about, "cells": [about, "-"]}
                for row, about in rows
            ],
        }
        for title, tab, rows in alerts if rows
    ]


__all__ = ["expiring_products", "remaining_lots", "supplies_alert_blocks_v1"]
