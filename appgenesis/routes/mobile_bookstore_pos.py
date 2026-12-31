"""Ponto de venda e caixa no app: o mesmo serviço, as mesmas regras e o mesmo acesso do site.

Sem internet não se vende: o app não guarda pedidos. Erros no formato do app (`MobileRoute`).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.modules.bookstore import cash as cash_service
from appgenesis.modules.bookstore import sales
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.sales import SaleLineInput
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.routes.bookstore.access import MenuAccess, access_for
from appgenesis.routes.bookstore.pos import (
    CloseBody,
    MovementBody,
    OpenBody,
    SaleBody,
    _cents,
    _customer,
    _euros,
    _payment,
    _sale_state,
    _state,
)
from appgenesis.routes.mobile_routes import MOBILE_API_PREFIX, MobileRoute, require_actor
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EDITAR
from appgenesis.services.request_cache import request_cache

router = APIRouter(prefix=f"{MOBILE_API_PREFIX}/bookstore/pos", tags=["mobile"], route_class=MobileRoute)

MENU_KEY = "livraria_pos"
NO_PERMISSION = "Não tem permissão para esta ação."


def _run(
    request: Request, operation: Callable[[Session, MenuAccess, Actor], dict[str, Any]] | None,
    needed: frozenset[str] = frozenset({ACTION_CRIAR}), with_state: bool = True,
) -> dict[str, Any]:
    """Valida o acesso, grava e devolve o estado. Erro de negócio devolve o estado atual, para o ecrã se corrigir."""
    with request_cache(), SessionLocal() as session:
        actor = require_actor(request, session)
        user = {"id": actor.user_id, "full_name": actor.full_name, "login_email": actor.login_email,
                "entity_user_id": actor.entity_user_id}
        access = access_for(session, user, actor.entity_id, MENU_KEY)
        result: dict[str, Any] = {}
        if operation is not None:
            if not needed & access.actions:
                raise HTTPException(403, detail={"code": "PEDIDO_RECUSADO", "message": NO_PERMISSION})
            try:
                result = operation(session, access, Actor(access.user["id"], access.user["full_name"]))
                session.commit()
            except CatalogError as error:
                session.rollback()
                state = _state(session, access) if with_state else None
                raise HTTPException(
                    409, detail={"code": "POS_RECUSADO", "message": str(error), "state": state}) from error
        return {**({"state": _state(session, access)} if with_state else {}), **result}


@router.get("/estado")
def mobile_pos_state(request: Request) -> dict[str, Any]:
    return _run(request, None)


@router.post("/venda")
def mobile_pos_sale(request: Request, body: SaleBody) -> dict[str, Any]:
    def sell(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        sale = sales.register_sale(
            session, access.entity_id, str(body.request_id),
            [SaleLineInput(row.book, row.quantity, _euros(row.price), _euros(row.percent), _euros(row.campaign))
             for row in body.lines],
            [_payment(row) for row in body.payments],
            actor, any_discount=ACTION_EDITAR in access.actions,
            customer=_customer(body.customer, access.entity_id),
            checkin_id=body.checkin, voucher_id=body.voucher,
        )
        return {"sale": _sale_state(sales.sale_detail(session, sale))}
    return _run(request, sell)


@router.post("/abrir")
def mobile_pos_open(request: Request, body: OpenBody) -> dict[str, Any]:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash_service.open_cash(session, access.entity_id, _euros(body.amount), actor)
        return {}
    return _run(request, run)


@router.post("/movimento")
def mobile_pos_movement(request: Request, body: MovementBody) -> dict[str, Any]:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash_service.register_cash_movement(
            session, access.entity_id, body.kind, _euros(body.amount), body.notes, actor)
        return {}
    return _run(request, run)


@router.post("/fechar")
def mobile_pos_close(request: Request, body: CloseBody) -> dict[str, Any]:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash = cash_service.close_cash(
            session, access.entity_id, body.number, _euros(body.expected), body.pieces, body.notes, actor,
            _euros(body.delivered))
        return {"closed": {
            "delivered": body.delivered,
            "number": cash.number, "expected": _cents(cash.expected_amount), "counted": _cents(cash.counted_amount),
        }}
    return _run(request, run)


__all__ = ["router"]
