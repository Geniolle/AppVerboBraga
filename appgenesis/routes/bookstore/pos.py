"""Ponto de venda: uma pagina propria e os pedidos que ela faz, em JSON.

Abrir, movimentar e fechar a caixa sao daqui: quem vende fecha a caixa, mesmo sem o menu Caixa.
Cada resposta traz o estado atual dos livros e da caixa, para o ecra se corrigir quando o pedido e recusado.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.models import BookstoreCashSession
from appgenesis.modules.bookstore import cash as cash_service
from appgenesis.modules.bookstore import catalog, sales
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.payment_methods import ensure_methods, list_methods
from appgenesis.modules.bookstore.sales import SaleLineInput
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.routes.bookstore.access import NO_ACCESS, MenuAccess, open_menu
from appgenesis.services.access_actions import ACTION_CRIAR
from appgenesis.services.request_cache import cached_request
from appgenesis.services.system_fields import format_created_at_v1
from appgenesis.web.templates import templates

router = APIRouter()

MENU_KEY = "livraria_pos"
ROUTE = MODULE_MENUS[MENU_KEY].route
NO_STORE = {"Cache-Control": "no-store"}
MAX_LINES = 200

Number = Annotated[int, Field(strict=True, ge=1, le=999_999_999)]
Cents = Annotated[int, Field(strict=True, ge=0, le=9_999_999)]


# ###################################################################################
# (1) PEDIDOS: O DINHEIRO VEM SEMPRE EM CENTIMOS INTEIROS
# ###################################################################################
class SaleLineBody(BaseModel):
    book: Number
    quantity: Annotated[int, Field(strict=True, ge=1, le=9999)]
    price: Cents


class SaleBody(BaseModel):
    request_id: UUID
    lines: Annotated[list[SaleLineBody], Field(min_length=1, max_length=MAX_LINES)]
    method: Number
    tendered: Cents | None = None


class OpenBody(BaseModel):
    amount: Cents


class MovementBody(BaseModel):
    kind: str
    amount: Cents
    notes: Annotated[str, Field(max_length=2000)]


class CloseBody(BaseModel):
    number: Number
    expected: Annotated[int, Field(strict=True)]
    # {valor da nota ou moeda em centimos: quantidade}
    pieces: dict[int, Annotated[int, Field(strict=True, ge=0, le=cash_service.MAX_PIECES)]]
    notes: Annotated[str, Field(max_length=2000)] = ""


# ###################################################################################
# (2) ESTADO DO ECRA
# ###################################################################################
def _cents(value: Decimal) -> int:
    return int(value * 100)


def _euros(cents: int) -> Decimal:
    return Decimal(cents) / 100


def _cash_state(session: Session, entity_id: int) -> dict[str, Any] | None:
    cash = cash_service.current_cash(session, entity_id)
    if cash is None:
        return None
    totals = cash_service.cash_totals(session, entity_id, [cash])[cash.id]
    return {
        "number": cash.number,
        "opened_at": format_created_at_v1(cash.opened_at),
        "opened_by": cash.opened_by_name,
        "stale": cash_service.is_stale(cash),
        "opening": _cents(totals.opening),
        "drawer_sales": _cents(totals.drawer_sales),
        "other_methods": [
            {"name": name, "amount": _cents(amount)} for name, amount, in_drawer in totals.methods if not in_drawer
        ],
        "reinforcement": _cents(totals.movements.get("reinforcement", cash_service.ZERO)),
        "handover": _cents(totals.movements.get("handover", cash_service.ZERO)),
        "refund": _cents(totals.movements.get("refund", cash_service.ZERO)),
        "expected": _cents(totals.expected),
        "sales": totals.sales_count,
        "movements": [
            {
                "kind": row.kind, "amount": _cents(row.amount), "notes": row.notes or "",
                "at": format_created_at_v1(row.created_at), "by": row.created_by_name,
            }
            for row in reversed(cash_service.list_cash_movements(session, cash))
        ],
    }


def _state(session: Session, access: MenuAccess) -> dict[str, Any]:
    entity_id = access.entity_id
    sold = sales.sold_quantities(session, entity_id)
    names = {
        kind: {row.id: row.name for row in catalog.list_items(session, entity_id, kind)} for kind in catalog.LIST_KINDS
    }
    return {
        "can_sell": ACTION_CRIAR in access.actions,
        "sell_without_stock": sales.allows_sale_without_stock(session, entity_id),
        "books": [
            {
                "number": row.number, "title": row.title, "price": _cents(row.price), "stock": row.stock_quantity,
                "sold": sold.get(row.id, 0), "cover": row.cover_path or "",
                "author": names["author"].get(row.author_id, ""),
                "publisher": names["publisher"].get(row.publisher_id, ""),
                "category": names["category"].get(row.category_id, ""),
                "codes": [code for code in (row.isbn, row.barcode) if code],
            }
            for row in catalog.list_products(session, entity_id) if row.is_active and row.price > 0
        ],
        "methods": [
            {"id": row.id, "name": row.name, "cash": row.gives_change}
            for row in list_methods(session, entity_id) if row.is_active and not row.is_credit
        ],
        "cash": _cash_state(session, entity_id),
        "suggested_opening": _cents(cash_service.last_counted(session, entity_id)),
    }


# ###################################################################################
# (3) PAGINA
# ###################################################################################
def _prepare(session: Session, access: MenuAccess) -> None:
    if ensure_methods(session, access.entity_id):
        session.commit()


@router.get(ROUTE, response_class=HTMLResponse, name=MENU_KEY)
@cached_request
def pos_page(request: Request) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        _prepare(session, access)
        menu = next(row for row in get_sidebar_menu_settings(session, access.entity_id) if row["key"] == MENU_KEY)
        return templates.TemplateResponse(
            request,
            "modules/bookstore/pos.html",
            {
                "title": menu["label"],
                "pos": {
                    "route": ROUTE,
                    # A venda por terminar fica no equipamento, separada por entidade e por pessoa.
                    "storage_key": f"{access.entity_id}:{access.user['id']}",
                    "seller": access.user["full_name"],
                    "denominations": cash_service.DENOMINATIONS,
                    "state": _state(session, access),
                },
            },
            headers=NO_STORE,
        )


# ###################################################################################
# (4) PEDIDOS DO ECRA
# ###################################################################################
def _reply(status_code: int = 200, **content: Any) -> Response:
    return JSONResponse({"ok": status_code == 200, **content}, status_code=status_code, headers=NO_STORE)


def _run(request: Request, operation: Callable[[Session, MenuAccess, Actor], dict[str, Any]] | None) -> Response:
    """Valida o acesso, grava e devolve o estado. Sem operacao, so devolve o estado."""
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            # O pedido e feito por JavaScript: a pagina de entrada, em HTML, passava por sucesso.
            if access.status_code == status.HTTP_302_FOUND:
                return _reply(401, error="A sessão terminou. Entre de novo para continuar.")
            return _reply(403, error=NO_ACCESS)
        result: dict[str, Any] = {}
        if operation is None:
            _prepare(session, access)
        else:
            if ACTION_CRIAR not in access.actions:
                return _reply(403, error="Não tem permissão para esta ação.")
            try:
                result = operation(session, access, Actor(access.user["id"], access.user["full_name"]))
                session.commit()
            except CatalogError as error:
                session.rollback()
                return _reply(409, error=str(error), state=_state(session, access))
        return _reply(state=_state(session, access), **result)


@router.get(f"{ROUTE}/estado", name=f"{MENU_KEY}_estado")
def pos_state(request: Request) -> Response:
    return _run(request, None)


@router.post(f"{ROUTE}/venda", name=f"{MENU_KEY}_venda")
def pos_sale(request: Request, body: SaleBody) -> Response:
    def sell(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        sale = sales.register_sale(
            session, access.entity_id, str(body.request_id),
            [SaleLineInput(line.book, line.quantity, _euros(line.price)) for line in body.lines],
            body.method, None if body.tendered is None else _euros(body.tendered), actor,
        )
        payment = sales.sale_payment(session, sale)
        return {"sale": {
            "number": sale.number, "total": _cents(sale.total), "books": sales.sale_books(session, sale),
            "method": payment.method_name, "cash": payment.tendered_amount is not None,
            "change": _cents(payment.change_amount),
        }}

    return _run(request, sell)


@router.post(f"{ROUTE}/abrir", name=f"{MENU_KEY}_abrir")
def pos_open(request: Request, body: OpenBody) -> Response:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash_service.open_cash(session, access.entity_id, _euros(body.amount), actor)
        return {}

    return _run(request, run)


@router.post(f"{ROUTE}/movimento", name=f"{MENU_KEY}_movimento")
def pos_movement(request: Request, body: MovementBody) -> Response:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash_service.register_cash_movement(
            session, access.entity_id, body.kind, _euros(body.amount), body.notes, actor)
        return {}

    return _run(request, run)


@router.post(f"{ROUTE}/fechar", name=f"{MENU_KEY}_fechar")
def pos_close(request: Request, body: CloseBody) -> Response:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash: BookstoreCashSession = cash_service.close_cash(
            session, access.entity_id, body.number, _euros(body.expected), body.pieces, body.notes, actor)
        return {"closed": {
            "number": cash.number, "expected": _cents(cash.expected_amount), "counted": _cents(cash.counted_amount),
        }}

    return _run(request, run)


__all__ = ["MENU_KEY", "ROUTE", "router"]
