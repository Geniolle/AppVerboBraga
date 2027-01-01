"""Ecras do modulo Mercadorias. docs/specs/mercadorias-v1.md

Etapa 1: os tres menus abrem e validam o acesso em access.open_menu, o mesmo da Livraria e da Cantina.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from appgenesis.db.session import SessionLocal
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.routes.bookstore.access import open_menu
from appgenesis.services.app_shell_context import get_app_shell_context_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.web.templates import templates

router = APIRouter(tags=["mercadorias"])

PRODUCTS_MENU, MOVEMENTS_MENU, REPORTS_MENU = (
    "mercadorias_produtos", "mercadorias_movimentos", "mercadorias_relatorios")


def _page(request: Request, menu_key: str) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, menu_key)
        if isinstance(access, Response):
            return access
        return templates.TemplateResponse(
            request,
            "modules/supplies/page.html",
            get_app_shell_context_v1(
                session, user_id=access.user["id"], entity_id=access.entity_id, menu_key=menu_key,
                visible_menu_keys=access.visible_menu_keys,
            ),
        )


@router.get(MODULE_MENUS[PRODUCTS_MENU].route, name=PRODUCTS_MENU, response_class=HTMLResponse)
@cached_request
def products_page(request: Request) -> Response:
    return _page(request, PRODUCTS_MENU)


@router.get(MODULE_MENUS[MOVEMENTS_MENU].route, name=MOVEMENTS_MENU, response_class=HTMLResponse)
@cached_request
def movements_page(request: Request) -> Response:
    return _page(request, MOVEMENTS_MENU)


@router.get(MODULE_MENUS[REPORTS_MENU].route, name=REPORTS_MENU, response_class=HTMLResponse)
@cached_request
def reports_page(request: Request) -> Response:
    return _page(request, REPORTS_MENU)


__all__ = ["router"]
