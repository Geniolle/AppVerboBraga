"""Quem ve os menus dos modulos pagos (ver appgenesis/modules/menus.py)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from appgenesis.domains.modules.permissions import ModuleAccessGranted, resolve_module_access
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.services.access_actions import ACTION_EXIBIR
from appgenesis.services.access_filter import resolve_menu_actions_map_v1


# ###################################################################################
# (1) VISIBILIDADE
# ###################################################################################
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
    active_modules = {
        module_key
        for module_key in {MODULE_MENUS[key].module_key for key in keys}
        if isinstance(resolve_module_access(session, int(entity_id), module_key), ModuleAccessGranted)
    }
    actions = resolve_menu_actions_map_v1(
        session, entity_id=entity_id, user_system_type=user_system_type, menu_keys=sorted(keys), user_id=user_id
    )
    return visible_menu_keys - {
        key for key in keys if MODULE_MENUS[key].module_key not in active_modules or ACTION_EXIBIR not in actions[key]
    }


__all__ = ["drop_unavailable_module_menus_v1"]
