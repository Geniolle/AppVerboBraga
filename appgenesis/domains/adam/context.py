"""Contexto autorizado e configuração da funcionalidade por entidade."""
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy import select

from appgenesis.models.modules.sidebar_menu_item import SidebarMenuItem
from appgenesis.domains.modules.permissions import ModuleAccessGranted, resolve_module_access
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.permissions import _get_user_linked_entity_ids, get_user_entity_permissions, is_entity_admin_v1
from appgenesis.services.page import resolve_visible_menu_keys_v1
from appgenesis.services.access_filter import can_act_on_menu_v1, hidden_tab_keys_v1
from appgenesis.services.entity_menu_data import get_entity_menu_data
from appgenesis.services.profile import ADAM_PERMISSION_KEY_V1


@dataclass
class Context:
    user_id: int
    entity_id: int
    email: str
    visible: set[str]
    admin: bool
    read_only: bool
    settings: dict[str, Any]
    request: Request | None = None
    actor: dict[str, Any] | None = None
    # Pedido feito no app: muda só o texto que diz onde carregar, nunca as permissões.
    app: bool = False


def load_context(request: Request, session) -> Context:
    """Contexto da sessão do site."""
    user = get_current_user(request, session)
    if user is None:
        raise HTTPException(401, "Sessão inválida.")
    return build_context(session, user, get_session_entity_id(request), request)


def build_context(session, user: dict[str, Any], entity_id: int | None, request: Request | None = None,
                  app: bool = False) -> Context:
    """Regras de acesso ao Adam, iguais no site e no app. `user` já vem autenticado."""
    permissions = get_user_entity_permissions(session, user["id"], user["login_email"], entity_id)
    if (entity_id is None or permissions["selected_entity_id"] != entity_id
            or entity_id not in permissions["allowed_data_entity_ids"]):
        raise HTTPException(403, "Entidade indisponível.")
    # Mesma consulta memorizada de get_user_entity_permissions (vínculos ativos da pessoa).
    if entity_id not in _get_user_linked_entity_ids(session, user["id"], require_active_entity=True):
        raise HTTPException(403, "Vínculo ativo necessário.")
    visible = resolve_visible_menu_keys_v1(session, user["id"], user["login_email"], entity_id)
    mappings = session.execute(select(SidebarMenuItem.item_key, SidebarMenuItem.module_key, SidebarMenuItem.is_active)
                               .where(SidebarMenuItem.item_key.in_(visible))).all()
    for menu, module, active in mappings:
        if not active or not isinstance(resolve_module_access(session, entity_id, module), ModuleAccessGranted):
            visible.discard(menu)
    admin = is_entity_admin_v1(session, user_id=user["id"], login_email=user["login_email"], entity_id=entity_id)
    settings = get_entity_menu_data(session, entity_id, "adam", "settings", {})
    return Context(user["id"], entity_id, user["login_email"], visible, admin,
                   bool(permissions["support_read_only"]), settings if isinstance(settings, dict) else {}, request, user, app)


def allows(session, ctx: Context, menu: str, action: str) -> bool:
    return menu in ctx.visible and can_act_on_menu_v1(
        session, user_id=ctx.user_id, entity_id=ctx.entity_id, menu_key=menu, action=action,
    )


def can_administer(session, ctx: Context) -> bool:
    return ctx.admin and not ctx.read_only and allows(session, ctx, "administrativo", "editar")


ADAM_TAB_KEY = "adam"
ADAM_TAB_MENU_KEY = "administrativo"


def adam_tab_granted_v1(session, ctx: Context) -> bool:
    """Acesso ao Adam por função, sem menu novo: o perfil dá o menu Administrativo e deixa o separador Adam visível.

    Tudo vem da configuração da própria entidade (perfis e funções); não há lista fixa de utilizadores.
    """
    if ADAM_TAB_MENU_KEY not in ctx.visible:
        return False
    hidden = hidden_tab_keys_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key=ADAM_TAB_MENU_KEY)
    return ADAM_TAB_KEY not in hidden


def adam_permission_granted_v1(session, ctx: Context) -> bool:
    """Permissão própria do Adam, dada por um perfil das funções da pessoa. Não exige o menu Administrativo."""
    return can_act_on_menu_v1(
        session, user_id=ctx.user_id, entity_id=ctx.entity_id, menu_key=ADAM_PERMISSION_KEY_V1, action="exibir",
    )


def can_use(session, ctx: Context) -> bool:
    return bool(not ctx.read_only and ctx.settings.get("enabled") and (
        (ctx.admin and allows(session, ctx, "administrativo", "exibir"))
        or adam_permission_granted_v1(session, ctx)
        or adam_tab_granted_v1(session, ctx)
    ))


def permitted(session, ctx: Context, capability) -> bool:
    if not can_use(session, ctx):
        return False
    if capability.key.startswith("transport."):
        from .transports import allowed
        if not allowed(session,ctx):
            return False
    from .menu_configuration import MENU_OPERATIONS, owner_settings_allowed
    if capability.key in MENU_OPERATIONS:
        if not owner_settings_allowed(session, ctx):
            return False
    from .teams import TEAM_CAPABILITIES
    if capability.key in TEAM_CAPABILITIES and not ctx.admin:
        # Nomes de pessoas: fora da administração, só quem lidera, e só as suas equipas.
        from .diagnostics import led_ids
        return bool(led_ids(session, ctx))
    if capability.key == "record.fill":
        from .record_fill import offered
        return offered(session, ctx)
    if capability.menu and not allows(session, ctx, capability.menu, "exibir"):
        return False
    if capability.writes:
        return bool(ctx.settings.get("execution") and not ctx.read_only and ctx.admin
                    and allows(session, ctx, capability.menu, capability.action)
                    and allows(session, ctx, "administrativo",
                                   "exibir" if capability.key in {"user.assign_department","user.remove_department"} else capability.action))
    if capability.key in {"authorization.list", "user.diagnose", "module.diagnose", "profile.list", "profile.diagnose", "function.list", "configuration.check"}:
        return ctx.admin
    return True
