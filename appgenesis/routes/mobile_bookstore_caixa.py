"""Caixa da Livraria no app: abrir, reforço ou retirada, e fechar com a contagem por nota e moeda.

Mesmo serviço, mesmas regras e mesmo acesso do site (menu livraria_caixa). Sem internet não se mexe na caixa.
Erros no formato do app (`MobileRoute`).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.modules.bookstore import cash as cash_service
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.routes.bookstore.access import MenuAccess, access_for
from appgenesis.routes.bookstore.pos import _cash_state, _cents, _euros
from appgenesis.routes.mobile_routes import MOBILE_API_PREFIX, MobileRoute, require_actor
from appgenesis.services.access_actions import ACTION_CRIAR
from appgenesis.services.request_cache import request_cache

router = APIRouter(prefix=f"{MOBILE_API_PREFIX}/bookstore/caixa", tags=["mobile"], route_class=MobileRoute)

MENU_KEY = "livraria_caixa"
NO_PERMISSION = "Não tem permissão para esta ação."


class OpenBody(BaseModel):
    amount: int = Field(ge=0)


class MovementBody(BaseModel):
    kind: str
    amount: int = Field(gt=0)
    notes: str = Field(default="", max_length=500)


class CloseBody(BaseModel):
    number: int
    expected: int
    pieces: dict[int, int]
    notes: str = Field(default="", max_length=500)
    delivered: int = Field(default=0, ge=0)


def _run(
    request: Request, operation: Any | None, needed: frozenset[str],
) -> dict[str, Any]:
    """Valida o acesso, grava e devolve o estado. Erro de negócio devolve o estado atual."""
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
                raise HTTPException(
                    409, detail={"code": "CAIXA_RECUSADA", "message": str(error),
                                 "state": _state(session, access)}) from error
        return {**_state(session, access), **result}


def _state(session: Session, access: MenuAccess) -> dict[str, Any]:
    cash = _cash_state(session, access.entity_id)
    return {
        "can_manage": ACTION_CRIAR in access.actions,
        "suggested_opening": _cents(cash_service.last_counted(session, access.entity_id)),
        "denominations": list(cash_service.DENOMINATIONS),
        "cash": cash,
    }


@router.get("")
def mobile_caixa_state(request: Request) -> dict[str, Any]:
    return _run(request, None, frozenset())


@router.post("/abrir")
def mobile_caixa_open(request: Request, body: OpenBody) -> dict[str, Any]:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash_service.open_cash(session, access.entity_id, _euros(body.amount), actor)
        return {}
    return _run(request, run, frozenset({ACTION_CRIAR}))


@router.post("/movimento")
def mobile_caixa_movement(request: Request, body: MovementBody) -> dict[str, Any]:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash_service.register_cash_movement(
            session, access.entity_id, body.kind, _euros(body.amount), body.notes, actor)
        return {}
    return _run(request, run, frozenset({ACTION_CRIAR}))


@router.post("/fechar")
def mobile_caixa_close(request: Request, body: CloseBody) -> dict[str, Any]:
    def run(session: Session, access: MenuAccess, actor: Actor) -> dict[str, Any]:
        cash = cash_service.close_cash(
            session, access.entity_id, body.number, _euros(body.expected), body.pieces, body.notes, actor,
            _euros(body.delivered))
        return {"closed": {
            "number": cash.number, "expected": _cents(cash.expected_amount), "counted": _cents(cash.counted_amount),
            "delivered": body.delivered,
        }}
    return _run(request, run, frozenset({ACTION_CRIAR}))


__all__ = ["router"]
