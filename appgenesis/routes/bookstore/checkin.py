"""Pagina que o QR do ponto de venda abre na camara do telemovel. docs/specs/livraria-pontos-v1.md

Quem compra nao tem menus da Livraria: basta a conta da entidade. Abrir a pagina nao faz o check-in.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.domains.modules.permissions import require_module_access
from appgenesis.models import Entity
from appgenesis.modules.bookstore import points
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.menus import BOOKSTORE_MODULE_KEY
from appgenesis.services.mobile_bookstore import points_view
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.web.templates import templates

router = APIRouter()

ROUTE = "/livraria/checkin"
# O endereco leva o codigo: nao pode ir para outros sites nem ficar guardado. Com no-referrer, o browser enviava
# o formulario sem origem e o pedido era recusado.
HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "same-origin"}
CLOSED = "Este código já não serve. Peça outro na livraria."


def checkin_url(token: str) -> str:
    return f"{ROUTE}/{token}"


def _page(request: Request, status_code: int = 200, **values: Any) -> Response:
    context = {"title": "Check-in", "message": "", "step": "", "token": "", "entity": "", "view": None, **values}
    return templates.TemplateResponse(
        request, "modules/bookstore/checkin.html", context, status_code=status_code, headers=HEADERS)


def _entity_name(session: Session, entity_id: int) -> str:
    return session.get(Entity, entity_id).name


@router.get(f"{ROUTE}/{{token}}", response_class=HTMLResponse, name="livraria_checkin")
def checkin_page(request: Request, token: str) -> Response:
    with SessionLocal() as session:
        row = points.find_open_checkin(session, token)
        if row is None:
            return _page(request, 404, message=CLOSED)
        entity = _entity_name(session, row.entity_id)
        user = get_current_user(request, session)
        if user is None:
            return _page(request, step="app", token=token, entity=entity)
        if get_session_entity_id(request) != row.entity_id:
            return _page(
                request, step="app", token=token, entity=entity,
                message=f"No site está noutra entidade. Faça o check-in na app, com a conta de {entity}.")
        return _page(request, step="confirm", token=token, entity=entity, person=user["full_name"])


@router.post(f"{ROUTE}/{{token}}", response_class=HTMLResponse, name="livraria_checkin_confirmar")
def checkin_confirm(request: Request, token: str) -> Response:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        entity_id = get_session_entity_id(request)
        if user is None or entity_id is None:
            return _page(request, 401, message="A sessão terminou. Entre no site e leia o código outra vez.")
        try:
            require_module_access(session, entity_id, BOOKSTORE_MODULE_KEY)
            points.claim_checkin(session, entity_id, user["entity_user_id"], token)
            session.commit()
        except (CatalogError, HTTPException) as error:
            session.rollback()
            return _page(request, 409, message=error.detail if isinstance(error, HTTPException) else str(error))
        return _page(
            request, step="done", entity=_entity_name(session, entity_id),
            view=points_view(session, entity_id, user["entity_user_id"]))


__all__ = ["ROUTE", "checkin_url", "router"]
