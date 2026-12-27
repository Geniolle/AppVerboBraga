"""Ecras do modulo Livraria. docs/specs/livraria-pos-v1.md

Etapa 1: so a entrada de cada menu, com o acesso ja validado no servidor.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from appgenesis.db.session import SessionLocal
from appgenesis.domains.modules.permissions import require_module_access
from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.modules.menus import BOOKSTORE_MODULE_KEY, MODULE_MENUS
from appgenesis.services.page import resolve_visible_menu_keys_v1
from appgenesis.services.permissions import get_user_entity_permissions
from appgenesis.services.request_cache import cached_request
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.web.templates import templates

router = APIRouter(tags=["livraria"])

NO_ACCESS = "Não tem acesso a este ecrã. Fale com o administrador da entidade."


# ###################################################################################
# (1) ACESSO
# ###################################################################################
def _require_menu(session, user: dict, entity_id: int | None, menu_key: str) -> None:
    """403 sem o modulo ativo na entidade da sessao ou sem o menu dado por uma funcao."""
    require_module_access(session, entity_id, BOOKSTORE_MODULE_KEY)
    permissions = get_user_entity_permissions(session, user["id"], user["login_email"], entity_id)
    # A mesma regra do menu lateral: o que nao aparece la, nao abre aqui.
    if permissions["selected_entity_id"] != entity_id or menu_key not in resolve_visible_menu_keys_v1(
        session, user["id"], user["login_email"], entity_id
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=NO_ACCESS)


# ###################################################################################
# (2) ECRAS
# ###################################################################################
def _open_screen(request: Request, menu_key: str) -> Response:
    with SessionLocal() as session:
        user = get_current_user(request, session)
        if user is None:
            return RedirectResponse(
                url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND
            )
        entity_id = get_session_entity_id(request)
        try:
            _require_menu(session, user, entity_id, menu_key)
        except HTTPException as error:
            return templates.TemplateResponse(
                request,
                "modules/bookstore/screen.html",
                {"title": "Sem acesso", "message": error.detail},
                status_code=error.status_code,
            )
        menu = next(row for row in get_sidebar_menu_settings(session, entity_id) if row["key"] == menu_key)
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
    if _menu.module_key == BOOKSTORE_MODULE_KEY:
        _add_screen(_menu_key, _menu.route)


__all__ = ["router"]
