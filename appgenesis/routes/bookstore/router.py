"""Ecras do modulo Livraria. docs/specs/livraria-pos-v1.md

Cada ecra tem o seu ficheiro. Os menus que ainda nao tem ecra so abrem a entrada, com o acesso ja validado.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from appgenesis.db.session import SessionLocal
from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.modules.menus import BOOKSTORE_MODULE_KEY, MODULE_MENUS
from appgenesis.routes.bookstore import cash, catalog, importing, pos, stock
from appgenesis.routes.bookstore.access import open_menu
from appgenesis.services.request_cache import cached_request
from appgenesis.web.templates import templates

router = APIRouter(tags=["livraria"])
router.include_router(catalog.router)
router.include_router(importing.router)
router.include_router(stock.router)
router.include_router(pos.router)
router.include_router(cash.router)

READY_MENUS = {screen.MENU_KEY for screen in (catalog, stock, pos, cash)}


# ###################################################################################
# (1) ECRAS EM PREPARACAO
# ###################################################################################
def _open_screen(request: Request, menu_key: str) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, menu_key)
        if isinstance(access, Response):
            return access
        menu = next(row for row in get_sidebar_menu_settings(session, access.entity_id) if row["key"] == menu_key)
        return templates.TemplateResponse(
            request,
            "modules/bookstore/screen.html",
            {
                "title": menu["label"],
                "icon": menu["menu_config"].get("sidebar_icon"),
                "message": "Este ecrã ainda está em preparação.",
            },
        )


def _add_screen(menu_key: str, path: str) -> None:
    @router.get(path, response_class=HTMLResponse, name=menu_key)
    @cached_request
    def screen(request: Request) -> Response:
        return _open_screen(request, menu_key)


for _menu_key, _menu in MODULE_MENUS.items():
    if _menu.module_key == BOOKSTORE_MODULE_KEY and _menu_key not in READY_MENUS:
        _add_screen(_menu_key, _menu.route)


__all__ = ["router"]
