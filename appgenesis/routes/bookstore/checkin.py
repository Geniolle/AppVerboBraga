"""Pagina que o QR do ponto de venda abre na camara do telemovel. docs/specs/livraria-pontos-v1.md

Quem compra nao tem menus da Livraria: basta a conta de uma entidade que compre na loja. Abrir a pagina nao faz o check-in.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from appgenesis.db.session import SessionLocal
from appgenesis.modules.bookstore import points
from appgenesis.modules.bookstore.buyers import buyer_entities, store_of
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.settings import store_identity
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
    context = {"title": "Check-in", "message": "", "step": "", "token": "", "entity": "", "logo": "", "view": None, **values}
    return templates.TemplateResponse(
        request, "modules/bookstore/checkin.html", context, status_code=status_code, headers=HEADERS)


@router.get(f"{ROUTE}/{{token}}", response_class=HTMLResponse, name="livraria_checkin")
def checkin_page(request: Request, token: str) -> Response:
    with SessionLocal() as session:
        row = points.find_open_checkin(session, token)
        if row is None:
            return _page(request, 404, message=CLOSED)
        entity, logo = store_identity(session, row.entity_id)
        user = get_current_user(request, session)
        if user is None:
            return _page(request, step="app", token=token, entity=entity, logo=logo)
        if get_session_entity_id(request) not in buyer_entities(session, row.entity_id):
            return _page(
                request, step="app", token=token, entity=entity, logo=logo,
                message=f"No site está numa entidade que não compra em {entity}. Faça o check-in na app.")
        return _page(request, step="confirm", token=token, entity=entity, logo=logo, person=user["full_name"])


@router.post(f"{ROUTE}/{{token}}", response_class=HTMLResponse, name="livraria_checkin_confirmar")
def checkin_confirm(request: Request, token: str) -> Response:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        entity_id = get_session_entity_id(request)
        if user is None or entity_id is None:
            return _page(request, 401, message="A sessão terminou. Entre no site e leia o código outra vez.")
        try:
            points.claim_checkin(session, entity_id, user["entity_user_id"], token)
            session.commit()
        except CatalogError as error:
            session.rollback()
            return _page(request, 409, message=str(error))
        store_id = store_of(session, entity_id)
        entity, logo = store_identity(session, store_id) if store_id else ("", "")
        return _page(
            request, step="done", entity=entity, logo=logo,
            view=points_view(session, entity_id, user["entity_user_id"]))


__all__ = ["ROUTE", "checkin_url", "router"]
