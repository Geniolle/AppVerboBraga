"""Quem ve os menus dos modulos pagos (ver appgenesis/modules/menus.py)."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from sqlalchemy.orm import Session

from appgenesis.domains.modules.permissions import ModuleAccessGranted, resolve_module_access
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.services.access_actions import ACTION_EXIBIR
from appgenesis.services.access_filter import resolve_menu_actions_map_v1


# ###################################################################################
# (1) VISIBILIDADE
# ###################################################################################
def _active_modules(session: Session, entity_id: int, menu_keys: Collection[str]) -> set[str]:
    return {
        module_key
        for module_key in {MODULE_MENUS[key].module_key for key in menu_keys}
        if isinstance(resolve_module_access(session, int(entity_id), module_key), ModuleAccessGranted)
    }


def drop_inactive_module_rows_v1(
    session: Session, rows: list[dict[str, Any]], *, entity_id: int | None, entity_scope: str,
) -> list[dict[str, Any]]:
    """Tira das listas da pagina (Definicoes, tickets) os menus dos modulos que a entidade nao tem ativos.

    A Owner ve todos: e ela que os configura para as outras entidades.
    """
    keys = {row["key"] for row in rows if row.get("key") in MODULE_MENUS}
    if not keys or entity_id is None or entity_scope == "owner":
        return rows
    active = _active_modules(session, entity_id, keys)
    return [row for row in rows if row.get("key") not in keys or MODULE_MENUS[row["key"]].module_key in active]


def drop_unavailable_module_menus_v1(
    session: Session,
    visible_menu_keys: set[str],
    *,
    entity_id: int | None,
    user_id: int | None,
    user_system_type: str | None,
) -> set[str]:
    """Tira os menus cujo modulo a entidade nao tem ativo, ou que a pessoa nao pode Exibir.

    Vale tambem para quem ve todos os menus: a funcao da acesso ao menu, nao ao modulo.
    """
    keys = {key for key in visible_menu_keys if key in MODULE_MENUS}
    if not keys:
        return visible_menu_keys
    if entity_id is None:
        return visible_menu_keys - keys
    active_modules = _active_modules(session, entity_id, keys)
    actions = resolve_menu_actions_map_v1(
        session, entity_id=entity_id, user_system_type=user_system_type, menu_keys=sorted(keys), user_id=user_id
    )
    return visible_menu_keys - {
        key for key in keys if MODULE_MENUS[key].module_key not in active_modules or ACTION_EXIBIR not in actions[key]
    }


__all__ = ["drop_inactive_module_rows_v1", "drop_unavailable_module_menus_v1"]
