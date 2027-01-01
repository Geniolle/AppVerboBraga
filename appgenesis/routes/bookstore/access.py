"""Entrada de todos os ecras da Livraria e da Cantina: login, modulo ativo na entidade e menu dado por uma funcao."""

from __future__ import annotations

from dataclasses import dataclass, replace

from fastapi import HTTPException, Request, status
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from appgenesis.domains.modules.permissions import require_module_access
from appgenesis.models import User
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.services.access_filter import resolve_menu_actions_v1
from appgenesis.services.page import resolve_visible_menu_keys_v1
from appgenesis.services.permissions import get_user_entity_permissions
from appgenesis.services.request_cache import ensure_request_cache
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.web.templates import templates

NO_ACCESS = "Não tem acesso a este ecrã. Fale com o administrador da entidade."


@dataclass(frozen=True)
class MenuAccess:
    user: dict
    entity_id: int
    visible_menu_keys: set[str]
    actions: frozenset[str]


# ###################################################################################
# (1) ACESSO
# ###################################################################################
def _resolve_access(session: Session, user: dict, entity_id: int | None, menu_key: str) -> MenuAccess:
    """403 sem o modulo ativo na entidade da sessao ou sem o menu dado por uma funcao."""
    # As gravacoes nao tem memoria do pedido: sem ela, este calculo demorava perto de 30 segundos em producao.
    # Fecha antes de gravar, para a gravacao ler sempre o estado real.
    with ensure_request_cache():
        return _read_access(session, user, entity_id, menu_key)


def _read_access(session: Session, user: dict, entity_id: int | None, menu_key: str) -> MenuAccess:
    require_module_access(session, entity_id, MODULE_MENUS[menu_key].module_key)
    permissions = get_user_entity_permissions(session, user["id"], user["login_email"], entity_id)
    visible = resolve_visible_menu_keys_v1(session, user["id"], user["login_email"], entity_id)
    # A mesma regra do menu lateral: o que nao aparece la, nao abre aqui.
    if permissions["selected_entity_id"] != entity_id or menu_key not in visible:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=NO_ACCESS)
    access = MenuAccess(user, entity_id, visible, frozenset())
    return replace(access, actions=menu_actions(session, access, menu_key))


def menu_actions(session: Session, access: MenuAccess, menu_key: str) -> frozenset[str]:
    """As acoes noutro menu do modulo, para um ecra que grava nos dois. Vazio sem acesso a esse menu."""
    if menu_key not in access.visible_menu_keys:
        return frozenset()
    return resolve_menu_actions_v1(
        session,
        entity_id=access.entity_id,
        user_system_type=session.get(User, access.user["id"]).system_type,
        menu_key=menu_key,
        user_id=access.user["id"],
    )


def refuse(request: Request, message: str, status_code: int = status.HTTP_403_FORBIDDEN) -> Response:
    return templates.TemplateResponse(
        request, "modules/bookstore/screen.html", {"title": "Sem acesso", "message": message}, status_code=status_code
    )


def open_menu(request: Request, session: Session, menu_key: str) -> MenuAccess | Response:
    """O acesso da pessoa a este menu, ou a resposta a devolver quando nao entra."""
    user = get_current_user(request, session)
    if user is None:
        return RedirectResponse(
            url="/login?error=Efetue login para continuar.", status_code=status.HTTP_302_FOUND
        )
    try:
        return _resolve_access(session, user, get_session_entity_id(request), menu_key)
    except HTTPException as error:
        return refuse(request, error.detail, error.status_code)


def access_for(session: Session, user: dict, entity_id: int, menu_key: str) -> MenuAccess:
    """Mesmo acesso para o app: sem cookie, quem chama ja validou o token e a entidade."""
    return _resolve_access(session, user, entity_id, menu_key)


__all__ = ["MenuAccess", "menu_actions", "open_menu", "refuse"]
