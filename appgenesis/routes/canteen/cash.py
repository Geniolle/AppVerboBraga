"""Ecra Caixa: o historico das caixas, as entregas, as formas de pagamento e as definicoes.

Vende-se e fecha-se a caixa no Ponto de venda.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, File, Form, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models import CanteenBuyerEntity, CanteenCashMovement, CanteenCashSession, CanteenPaymentMethod
from appgenesis.models.bookstore import HANDOVER_KINDS
from appgenesis.models.canteen import canteen_document
from appgenesis.modules.bookstore import buyers
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.covers import MAX_MB, delete_cover, store_cover
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.modules.canteen import cash as service
from appgenesis.modules.canteen import handovers, payment_methods, sales, settings
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.routes.bookstore.access import MenuAccess, open_menu, refuse
from appgenesis.routes.bookstore.values import money, record_key
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EDITAR, ACTION_ELIMINAR
from appgenesis.services.app_shell_context import get_app_shell_context_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.services.system_fields import format_created_at_v1
from appgenesis.web.templates import templates

router = APIRouter()

MENU_KEY = "cantina_caixa"
ROUTE = MODULE_MENUS[MENU_KEY].route
CASH_TAB, HANDOVERS_TAB, METHODS_TAB, SETTINGS_TAB = "caixas", "entregas", "formas", "definicoes"
TABS = {
    CASH_TAB: "Caixas", HANDOVERS_TAB: "Entregas", METHODS_TAB: "Formas de pagamento",
    SETTINGS_TAB: "Definições",
}
KIND_LABELS = {
    "reinforcement": "Reforço", "handover": "Retirada para a Tesouraria",
    "closing_handover": "Entrega à Tesouraria no fecho", "refund": "Devolução",
    "expense": "Compra paga da gaveta",
}
YES, INACTIVE = "sim", "inativo"


# ###################################################################################
# (1) VALORES PARA O ECRA
# ###################################################################################
def _signed(value: Any) -> str:
    return money(value).replace("-", "−")


def _cash_row(cash: CanteenCashSession, totals: service.CashTotals) -> dict[str, Any]:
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
        "total": _signed(totals.sales_total),
        "difference": "-" if is_open else _signed(difference),
        "wrong": bool(difference),
    }


def _piece(cents: int) -> str:
    return f"{cents // 100} €" if cents >= 100 else f"{cents} cêntimos" if cents > 1 else "1 cêntimo"


def _receipt(row: CanteenCashMovement) -> str:
    """O estado de uma entrega, numa frase."""
    if row.kind not in HANDOVER_KINDS:
        return ""
    if row.received_at is None:
        return "Por confirmar"
    return f"{row.received_by_name} recebeu {money(row.received_amount)}"


def _handover_row(row: CanteenCashMovement, cash_number: int, user_id: int) -> dict[str, Any]:
    confirmed = row.received_at is not None
    difference = row.received_amount - row.amount if confirmed else None
    return {
        "key": row.id, "cash": cash_number, "at": format_created_at_v1(row.created_at), "by": row.created_by_name,
        "origin": "No fecho" if row.kind == "closing_handover" else "Durante a caixa",
        "amount": money(row.amount), "reason": row.notes or "", "confirmed": confirmed,
        # Quem entregou ve a entrega, mas nao a confirma.
        "own": row.created_by_user_id == user_id,
        "received": money(row.received_amount) if confirmed else "-",
        "difference": _signed(difference) if confirmed else "-", "wrong": bool(difference),
        "received_by": row.received_by_name or "-", "notes": row.received_notes or "",
        "received_at": format_created_at_v1(row.received_at) if confirmed else "-",
    }


def _cash_detail(session: Session, cash: CanteenCashSession, totals: service.CashTotals) -> dict[str, Any]:
    counted = cash.count_details or {}
    delivered = totals.movements.get("closing_handover", 0)
    return {
        **_cash_row(cash, totals),
        "notes": cash.notes or "",
        "summary": [
            ("Fundo de abertura", money(totals.opening)),
            ("Vendas em dinheiro", money(totals.drawer_sales)),
            *([("Dívidas recebidas em dinheiro", money(totals.drawer_debts))] if totals.drawer_debts else []),
            ("Reforços", money(totals.movements.get("reinforcement", 0))),
            ("Retirado para a Tesouraria", _signed(-totals.movements.get("handover", 0))),
            ("Devoluções", _signed(-totals.movements.get("refund", 0))),
            ("Compras pagas da gaveta", _signed(-totals.movements.get("expense", 0))),
            ("Deve haver", money(totals.expected)),
            ("Contado", "-" if cash.counted_amount is None else money(cash.counted_amount)),
        ],
        "delivery": [
            ("Entregue à Tesouraria no fecho", money(delivered)),
            ("Ficou na gaveta", money(cash.counted_amount - delivered)),
        ] if delivered else [],
        "others": [
            *([("Vendido a crédito", money(totals.credit))] if totals.credit else []),
            *([("Crédito de vendas anuladas", _signed(-totals.credit_cancelled))] if totals.credit_cancelled else []),
            *([("Dívidas recebidas", money(totals.debts_total))] if totals.debts else []),
            *((name, money(amount)) for name, amount, in_drawer in totals.methods if not in_drawer),
            *((f"Devolvido em {name}", _signed(-amount)) for name, amount, in_drawer in totals.refunds if not in_drawer),
        ],
        "voided": totals.voided_count,
        "gifts": totals.gifts,
        "items": str(totals.books).replace("-", "−"),
        "pieces": [
            (_piece(value), counted[str(value)], money(Decimal(value * counted[str(value)]) / 100))
            for value in service.DENOMINATIONS if str(value) in counted
        ],
        "movements": [
            {
                "at": format_created_at_v1(row.created_at), "kind": KIND_LABELS[row.kind], "amount": money(row.amount),
                "notes": row.notes or "-", "by": row.created_by_name, "receipt": _receipt(row),
            }
            for row in service.list_cash_movements(session, cash)
        ],
        "debt_rows": [
            {
                "at": format_created_at_v1(row.paid_at), "document": canteen_document(number), "method": row.method_name,
                "amount": money(row.amount), "by": row.received_by_name,
            }
            for row, number in service.list_received_debts(session, cash)
        ],
        "sale_rows": [
            {
                "document": row.sale.document_number, "at": format_created_at_v1(row.sale.sold_at),
                "titles": ", ".join(f"{line.quantity} × {line.title}" for line in row.lines),
                "method": ", ".join(payment.method_name for payment in row.original),
                "customer": row.customer_name, "due": money(row.due) if row.due else "",
                "discount": money(row.sale.discount_total) if row.sale.discount_total else "",
                "gift": row.sale.gift_reason or "", "value": money(row.sale.subtotal),
                "total": money(row.sale.total), "by": row.sale.seller_name,
                "voided": row.sale.status == "voided", "voided_by": row.sale.voided_by_name,
                "voided_at": format_created_at_v1(row.sale.voided_at) if row.sale.voided_at else "",
                "reason": row.sale.void_reason,
            }
            for row in sales.list_sales(session, cash)
        ],
    }


def _method_values(row: CanteenPaymentMethod) -> dict[str, str]:
    return {
        "nome": row.name, "ordem": str(row.display_order), "dinheiro": YES if row.goes_to_drawer else "nao",
        "estado": "ativo" if row.is_active else INACTIVE, "credito": YES if row.is_credit else "",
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


def _handovers_context(
    session: Session, access: MenuAccess, editing: int | None, typed: dict[str, str] | None
) -> dict[str, Any]:
    rows = [
        _handover_row(row, number, access.user["id"])
        for row, number in handovers.list_handovers(session, access.entity_id)
    ]
    chosen = next((row for row in rows if row["key"] == editing), None)
    return {
        "pending_rows": [row for row in rows if not row["confirmed"]],
        "confirmed_rows": [row for row in rows if row["confirmed"]],
        "detail": chosen,
        "edit_values": typed or {},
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
        "edit_values": {**(_method_values(chosen) if chosen else {}), **(typed or {})},
        "found": editing is None or chosen is not None,
    }


def _percent_text(value: Decimal | None) -> str:
    return "" if value is None else f"{value.normalize():f}".replace(".", ",")


def _settings_context(session: Session, access: MenuAccess, typed: dict[str, Any] | None) -> dict[str, Any]:
    row = settings.read_settings(session, access.entity_id)
    served = buyers.served_entities(session, access.entity_id, CanteenBuyerEntity)
    # So a entidade Owner vende a pessoas de outras entidades.
    choices = (buyers.entity_choices(session, access.entity_id, CanteenBuyerEntity)
               if buyers.can_serve_others(session, access.entity_id) else [])
    return {
        "values": typed or {
            "limite": _percent_text(row.discount_limit), "cabecalho": row.receipt_header, "rodape": row.receipt_footer,
            "loja": row.store_name, "sem_stock": YES if row.sell_without_stock else "nao",
            "ofertas": YES if row.sellers_can_gift else "nao", "margem": _percent_text(row.target_margin),
            "compradoras": [str(entity.entity_number) for entity in choices if entity.id in served],
            "checkin": row.checkin, "impressora": row.printing,
        },
        "buyer_choices": [(str(entity.entity_number), entity.name) for entity in choices],
        "found": True, "receipt_limit": settings.MAX_RECEIPT_TEXT, "name_limit": settings.MAX_STORE_NAME,
        "logo": row.logo, "logo_max_mb": MAX_MB,
    }


def _page(
    request: Request, session: Session, access: MenuAccess, tab: str, editing: int | None = None,
    typed: dict[str, Any] | None = None, error: str = "",
) -> Response:
    values = (
        _cash_context(session, access, editing) if tab == CASH_TAB
        else _handovers_context(session, access, editing, typed) if tab == HANDOVERS_TAB
        else _settings_context(session, access, typed) if tab == SETTINGS_TAB
        else _methods_context(session, access, editing, typed)
    )
    if not values["found"]:
        return refuse(request, "Este registo já não existe.", status.HTTP_404_NOT_FOUND)
    pos = MODULE_MENUS["cantina_pos"]
    pending = handovers.count_pending(session, access.entity_id)
    tabs = {**TABS, HANDOVERS_TAB: f"{TABS[HANDOVERS_TAB]} ({pending})"} if pending else TABS
    return templates.TemplateResponse(
        request,
        "modules/canteen/cash.html",
        {
            **get_app_shell_context_v1(
                session, user_id=access.user["id"], entity_id=access.entity_id, menu_key=MENU_KEY,
                visible_menu_keys=access.visible_menu_keys,
            ),
            "route": ROUTE,
            "tabs": list(tabs.items()),
            "tab": tab,
            "editing": editing,
            "pos_route": pos.route if "cantina_pos" in access.visible_menu_keys else "",
            "can_create": ACTION_CRIAR in access.actions,
            "can_edit": ACTION_EDITAR in access.actions,
            "can_delete": ACTION_ELIMINAR in access.actions,
            "error": error,
            **values,
        },
        status_code=422 if error else 200,
        headers={"Cache-Control": "no-store"},
    )


def _back(tab: str = METHODS_TAB, **message: str) -> Response:
    return RedirectResponse(
        url=f"{ROUTE}?{urlencode({'tab': tab, **message})}", status_code=status.HTTP_303_SEE_OTHER)


@router.get(ROUTE, response_class=HTMLResponse, name=MENU_KEY)
@cached_request
def cash_page(request: Request, tab: str = CASH_TAB, editar: str = "") -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        key = record_key(editar)
        if tab not in TABS or (editar and (key is None or tab == SETTINGS_TAB)):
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


# ###################################################################################
# (4) ENTREGAS A TESOURARIA
# ###################################################################################
@router.post(f"{ROUTE}/entregas", response_class=HTMLResponse, name=f"{MENU_KEY}_entregas")
def handover_confirm(
    request: Request, editar: str = "", recebido: str = Form(""), nota: str = Form(""),
) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        if ACTION_EDITAR not in access.actions:
            return refuse(request, "Não tem permissão para esta ação.")
        key = record_key(editar)
        if key is None:
            return refuse(request, "Este registo já não existe.", status.HTTP_404_NOT_FOUND)
        try:
            handovers.confirm_handover(
                session, access.entity_id, key, recebido, nota, Actor(access.user["id"], access.user["full_name"]))
            session.commit()
        except CatalogError as error:
            session.rollback()
            typed = {"recebido": recebido, "nota": nota}
            return _page(request, session, access, HANDOVERS_TAB, key, typed, str(error))
        return _back(HANDOVERS_TAB, success="Entrega confirmada.")


# ###################################################################################
# (5) DEFINICOES
# ###################################################################################
@router.post(f"{ROUTE}/definicoes", response_class=HTMLResponse, name=f"{MENU_KEY}_definicoes")
def cash_settings_save(
    request: Request, limite: str = Form(""), cabecalho: str = Form(""), rodape: str = Form(""), loja: str = Form(""),
    sem_stock: str = Form(""), ofertas: str = Form(""), margem: str = Form(""), checkin: str = Form(""),
    impressora: str = Form(""), compradoras: list[str] = Form([]),
    logotipo: UploadFile | None = File(None), retirar_logotipo: str = Form(""),
) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        if ACTION_EDITAR not in access.actions:
            return refuse(request, "Não tem permissão para esta ação.")
        entity_id, new_logo = access.entity_id, ""
        try:
            settings.save_settings(
                session, entity_id, limite, cabecalho, rodape, loja, sem_stock == YES, ofertas == YES, margem,
                checkin == YES, bool(impressora))
            if buyers.can_serve_others(session, entity_id):
                buyers.save_served_entities(session, entity_id, compradoras, CanteenBuyerEntity)
            old_logo = settings.read_settings(session, entity_id).logo
            if logotipo is not None and logotipo.filename:
                new_logo = store_cover(logotipo.file, "O logótipo")
                settings.save_logo(session, entity_id, new_logo)
            elif retirar_logotipo:
                settings.save_logo(session, entity_id, None)
            logo = settings.read_settings(session, entity_id).logo
            session.commit()
        except CatalogError as error:
            session.rollback()
            typed = {
                "limite": limite, "cabecalho": cabecalho, "rodape": rodape, "loja": loja,
                "sem_stock": sem_stock, "ofertas": ofertas, "margem": margem,
                "checkin": checkin == YES, "impressora": bool(impressora), "compradoras": compradoras,
            }
            return _page(request, session, access, SETTINGS_TAB, typed=typed, error=str(error))
        except Exception:
            # O ficheiro so fica no disco se a base de dados ficar com ele.
            delete_cover(new_logo)
            raise
        if old_logo != logo:
            delete_cover(old_logo)
        return _back(SETTINGS_TAB, success="Definições guardadas.")


__all__ = ["MENU_KEY", "ROUTE", "router"]
