"""Ecra Caixa: o historico das caixas e as formas de pagamento. Vende-se e fecha-se a caixa no Ponto de venda."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models import BookstoreCashSession, BookstorePaymentMethod
from appgenesis.modules.bookstore import cash as service
from appgenesis.modules.bookstore import payment_methods, sales
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.routes.bookstore.access import MenuAccess, open_menu, refuse
from appgenesis.routes.bookstore.values import money, record_key
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EDITAR, ACTION_ELIMINAR
from appgenesis.services.app_shell_context import get_app_shell_context_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.services.system_fields import format_created_at_v1
from appgenesis.web.templates import templates

router = APIRouter()

MENU_KEY = "livraria_caixa"
ROUTE = MODULE_MENUS[MENU_KEY].route
CASH_TAB, METHODS_TAB = "caixas", "formas"
TABS = {CASH_TAB: "Caixas", METHODS_TAB: "Formas de pagamento"}
KIND_LABELS = {"reinforcement": "Reforço", "handover": "Retirada para a Tesouraria", "refund": "Devolução"}
YES, INACTIVE = "sim", "inativo"


# ###################################################################################
# (1) VALORES PARA O ECRA
# ###################################################################################
def _signed(value: Any) -> str:
    return money(value).replace("-", "−")


def _cash_row(cash: BookstoreCashSession, totals: service.CashTotals) -> dict[str, Any]:
    is_open = cash.status == "open"
    difference = None if is_open else cash.counted_amount - cash.expected_amount
    return {
        "key": cash.number,
        "is_open": is_open,
        "opened_at": format_created_at_v1(cash.opened_at),
        "opened_by": cash.opened_by_name,
        "closed_at": format_created_at_v1(cash.closed_at) if cash.closed_at else "-",
        "closed_by": cash.closed_by_name or "-",
        "sales": totals.sales_count,
        "total": money(totals.sales_total),
        "difference": "-" if is_open else _signed(difference),
        "wrong": bool(difference),
    }


def _piece(cents: int) -> str:
    return f"{cents // 100} €" if cents >= 100 else f"{cents} cêntimos" if cents > 1 else "1 cêntimo"


def _cash_detail(session: Session, cash: BookstoreCashSession, totals: service.CashTotals) -> dict[str, Any]:
    counted = cash.count_details or {}
    return {
        **_cash_row(cash, totals),
        "notes": cash.notes or "",
        "summary": [
            ("Fundo de abertura", money(totals.opening)),
            ("Vendas em dinheiro", money(totals.drawer_sales)),
            ("Reforços", money(totals.movements.get("reinforcement", 0))),
            ("Retirado para a Tesouraria", _signed(-totals.movements.get("handover", 0))),
            ("Devoluções", _signed(-totals.movements.get("refund", 0))),
            ("Deve haver", money(totals.expected)),
            ("Contado", "-" if cash.counted_amount is None else money(cash.counted_amount)),
        ],
        "others": [(name, money(amount)) for name, amount, in_drawer in totals.methods if not in_drawer],
        "books": totals.books,
        "pieces": [
            (_piece(value), counted[str(value)], money(Decimal(value * counted[str(value)]) / 100))
            for value in service.DENOMINATIONS if str(value) in counted
        ],
        "movements": [
            {
                "at": format_created_at_v1(row.created_at), "kind": KIND_LABELS[row.kind], "amount": money(row.amount),
                "notes": row.notes or "-", "by": row.created_by_name,
            }
            for row in service.list_cash_movements(session, cash)
        ],
        "sale_rows": [
            {
                "number": sale.number, "at": format_created_at_v1(sale.sold_at), "titles": titles, "method": method,
                "total": money(sale.total), "by": sale.seller_name,
            }
            for sale, titles, method in sales.list_sales(session, cash)
        ],
    }


def _method_values(row: BookstorePaymentMethod) -> dict[str, str]:
    return {
        "nome": row.name, "ordem": str(row.display_order), "dinheiro": YES if row.goes_to_drawer else "nao",
        "estado": "ativo" if row.is_active else INACTIVE,
    }


# ###################################################################################
# (2) PAGINA
# ###################################################################################
def _cash_context(session: Session, access: MenuAccess, editing: int | None) -> dict[str, Any]:
    rows = service.list_cash(session, access.entity_id)
    totals = service.cash_totals(session, access.entity_id, rows)
    chosen = next((row for row in rows if row.number == editing), None)
    return {
        "cash_rows": [_cash_row(row, totals[row.id]) for row in rows],
        "detail": _cash_detail(session, chosen, totals[chosen.id]) if chosen else None,
        "found": editing is None or chosen is not None,
    }


def _methods_context(
    session: Session, access: MenuAccess, editing: int | None, typed: dict[str, str] | None
) -> dict[str, Any]:
    if payment_methods.ensure_methods(session, access.entity_id):
        session.commit()
    rows = payment_methods.list_methods(session, access.entity_id)
    chosen = next((row for row in rows if row.id == editing), None)
    return {
        "active_rows": [row for row in rows if row.is_active],
        "inactive_rows": [row for row in rows if not row.is_active],
        "create_values": typed if editing is None else None,
        "edit_values": typed or (_method_values(chosen) if chosen else {}),
        "found": editing is None or chosen is not None,
    }


def _page(
    request: Request, session: Session, access: MenuAccess, tab: str, editing: int | None = None,
    typed: dict[str, str] | None = None, error: str = "",
) -> Response:
    values = (
        _cash_context(session, access, editing) if tab == CASH_TAB
        else _methods_context(session, access, editing, typed)
    )
    if not values["found"]:
        return refuse(request, "Este registo já não existe.", status.HTTP_404_NOT_FOUND)
    pos = MODULE_MENUS["livraria_pos"]
    return templates.TemplateResponse(
        request,
        "modules/bookstore/cash.html",
        {
            **get_app_shell_context_v1(
                session, user_id=access.user["id"], entity_id=access.entity_id, menu_key=MENU_KEY,
                visible_menu_keys=access.visible_menu_keys,
            ),
            "route": ROUTE,
            "tabs": list(TABS.items()),
            "tab": tab,
            "editing": editing,
            "pos_route": pos.route if "livraria_pos" in access.visible_menu_keys else "",
            "can_create": ACTION_CRIAR in access.actions,
            "can_edit": ACTION_EDITAR in access.actions,
            "can_delete": ACTION_ELIMINAR in access.actions,
            "error": error,
            **values,
        },
        status_code=422 if error else 200,
        headers={"Cache-Control": "no-store"},
    )


def _back(**message: str) -> Response:
    return RedirectResponse(
        url=f"{ROUTE}?{urlencode({'tab': METHODS_TAB, **message})}", status_code=status.HTTP_303_SEE_OTHER)


@router.get(ROUTE, response_class=HTMLResponse, name=MENU_KEY)
@cached_request
def cash_page(request: Request, tab: str = CASH_TAB, editar: str = "") -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        key = record_key(editar)
        if tab not in TABS or (editar and key is None):
            return refuse(request, "Este registo já não existe.", status.HTTP_404_NOT_FOUND)
        return _page(request, session, access, tab, key)


# ###################################################################################
# (3) FORMAS DE PAGAMENTO
# ###################################################################################
@router.post(ROUTE, response_class=HTMLResponse, name=f"{MENU_KEY}_gravar")
def cash_save(
    request: Request, editar: str = "", operacao: str = Form("guardar"), nome: str = Form(""),
    ordem: str = Form(""), dinheiro: str = Form(""), estado: str = Form(""),
) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        key, deleting = record_key(editar), operacao == "eliminar"
        needed = ACTION_ELIMINAR if deleting else ACTION_EDITAR if editar else ACTION_CRIAR
        if needed not in access.actions:
            return refuse(request, "Não tem permissão para esta ação.")
        if editar and key is None:
            return refuse(request, "Este registo já não existe.", status.HTTP_404_NOT_FOUND)
        try:
            if deleting:
                payment_methods.delete_method(session, access.entity_id, key)
            else:
                payment_methods.save_method(
                    session, access.entity_id, nome, ordem, dinheiro == YES, estado != INACTIVE, key)
            session.commit()
        except CatalogError as error:
            session.rollback()
            if deleting:
                return _back(error=str(error))
            typed = {"nome": nome, "ordem": ordem, "dinheiro": dinheiro, "estado": estado}
            return _page(request, session, access, METHODS_TAB, key, typed, str(error))
        return _back(success="Forma de pagamento eliminada." if deleting else "Forma de pagamento guardada.")


__all__ = ["MENU_KEY", "ROUTE", "router"]
