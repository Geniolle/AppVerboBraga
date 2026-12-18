"""Contexto autorizado e configuração da funcionalidade por entidade."""
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy import select
from appgenesis.models import MemberEntity, User
from appgenesis.models.modules.sidebar_menu_item import SidebarMenuItem
from appgenesis.domains.modules.permissions import ModuleAccessGranted, resolve_module_access
from appgenesis.services.session import get_current_user, get_session_entity_id
from appgenesis.services.permissions import get_user_entity_permissions, is_entity_admin_v1
from appgenesis.services.page import resolve_visible_menu_keys_v1
from appgenesis.services.access_filter import can_act_on_menu_v1
from appgenesis.services.entity_menu_data import get_entity_menu_data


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


def load_context(request: Request, session) -> Context:
    user = get_current_user(request, session)
    if user is None:
        raise HTTPException(401, "Sessão inválida.")
    entity_id = get_session_entity_id(request)
    permissions = get_user_entity_permissions(session, user["id"], user["login_email"], entity_id)
    if (entity_id is None or permissions["selected_entity_id"] != entity_id
            or entity_id not in permissions["allowed_data_entity_ids"]):
        raise HTTPException(403, "Entidade indisponível.")
    if not session.scalar(select(MemberEntity.id).join(User, User.member_id == MemberEntity.member_id)
                          .where(User.id == user["id"], MemberEntity.entity_id == entity_id,
                                 MemberEntity.status == "active").limit(1)):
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
                   bool(permissions["support_read_only"]), settings if isinstance(settings, dict) else {}, request, user)


def allows(session, ctx: Context, menu: str, action: str) -> bool:
    return menu in ctx.visible and can_act_on_menu_v1(
        session, user_id=ctx.user_id, entity_id=ctx.entity_id, menu_key=menu, action=action,
    )


def can_administer(session, ctx: Context) -> bool:
    return ctx.admin and not ctx.read_only and allows(session, ctx, "administrativo", "editar")


def can_use(session, ctx: Context) -> bool:
    return bool(not ctx.read_only and ctx.settings.get("enabled") and (
        (ctx.admin and allows(session, ctx, "administrativo", "exibir"))
        or allows(session, ctx, "adam", "exibir")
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
    if capability.menu and not allows(session, ctx, capability.menu, "exibir"):
        return False
    if capability.writes:
        return bool(ctx.settings.get("execution") and not ctx.read_only and ctx.admin
                    and allows(session, ctx, capability.menu, capability.action)
                    and allows(session, ctx, "administrativo",
                                   "exibir" if capability.key in {"user.assign_department","user.remove_department"} else capability.action))
    if capability.key in {"authorization.diagnose", "authorization.list", "user.diagnose", "module.diagnose", "profile.list", "profile.diagnose", "function.list", "configuration.check"}:
        return ctx.admin
    return True
