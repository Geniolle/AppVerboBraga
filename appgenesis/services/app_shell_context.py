"""O que a barra lateral precisa numa pagina de modulo, fora de /users/new, sem montar o painel inteiro."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import Entity
from appgenesis.services.page import _resolve_sidebar_menu_context
from appgenesis.services.permissions import linked_entity_profile_scope_v1
from appgenesis.services.profile import get_user_personal_data


def get_app_shell_context_v1(
    session: Session, *, user_id: int, entity_id: int, menu_key: str, visible_menu_keys: set[str]
) -> dict[str, Any]:
    """`visible_menu_keys` vem de resolve_visible_menu_keys_v1, a regra do menu lateral."""
    scope = linked_entity_profile_scope_v1(session, user_id, entity_id)
    if scope is None:
        scope = session.scalar(select(Entity.profile_scope).where(Entity.id == entity_id))
    scope = str(scope or "").strip().lower()
    menus = _resolve_sidebar_menu_context(session, False, scope, entity_id)
    menu = next(row for row in menus["sidebar_menu_settings"] if row["key"] == menu_key)
    section = next(
        (item for item in menus["sidebar_section_options"] if item["key"] == menu.get("sidebar_section_key")), None
    )
    return {
        "sidebar_menu_settings": menus["sidebar_menu_settings"],
        "sidebar_section_options": menus["sidebar_section_options"],
        "visible_sidebar_menu_keys": visible_menu_keys,
        "current_entity_scope": scope,
        "user_personal_data": get_user_personal_data(session, user_id, entity_id),
        # Fora do painel os menus normais sao ligacoes: o JavaScript que troca de menu nao esta na pagina.
        "sidebar_as_links": True,
        "active_module_menu": menu_key,
        "module_title": menu["label"],
        "module_section_label": section["label"] if section else "",
    }


__all__ = ["get_app_shell_context_v1"]
