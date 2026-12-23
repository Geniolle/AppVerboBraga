"""Ações da lista de um processo, por aba.

O processo define que ações existem em cada aba; o perfil continua a definir quem as usa.
Vive em menu_config["list_actions_off"] = {chave_da_aba: [ações desligadas]}; sem nada, tudo ligado.
docs/specs/acoes-da-lista-v1.md
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, select

from appgenesis.models import SidebarMenuSetting
from appgenesis.services.process_settings.normalizers import menu_row_entity_id_v1

LIST_ACTIONS_OFF_KEY = "list_actions_off"
# "Exibir detalhes" fica sempre.
LIST_ACTIONS = (("copiar", "Copiar"), ("editar", "Editar"), ("eliminar", "Eliminar"))


def disabled_list_actions_v1(menu_config: Any, *tab_keys: Any) -> set[str]:
    """Ações desligadas em qualquer das abas indicadas."""
    stored = menu_config.get(LIST_ACTIONS_OFF_KEY) if isinstance(menu_config, dict) else None
    if not isinstance(stored, dict):
        return set()
    disabled: set[str] = set()
    for tab_key in tab_keys:
        disabled.update(stored.get(str(tab_key or "").strip().lower() or "__geral__") or [])
    return disabled


def list_action_tabs_v1(setting: dict[str, Any]) -> list[dict[str, Any]]:
    """Abas do processo (dados e consulta) com as ações desligadas, para Definições."""
    from appgenesis.services.process_tabs import resolve_process_tabs_v1

    menu_key = str(setting.get("key") or "").strip().lower()
    tabs = [(tab.key, tab.label) for tab in resolve_process_tabs_v1(menu_key, [setting])]
    return [
        {"key": key, "label": label, "off": disabled_list_actions_v1(setting.get("menu_config"), key)}
        for key, label in tabs or [("__geral__", str(setting.get("label") or menu_key))]
    ]


def update_sidebar_menu_list_actions_v1(
    session: Any, menu_key: str, tab_keys: list[str], enabled: list[str]
) -> tuple[bool, str]:
    """Grava o que ficou desmarcado em cada aba do formulário; `enabled` é "aba:ação"."""
    clean_menu_key = str(menu_key or "").strip().lower()
    row = session.execute(
        select(SidebarMenuSetting).where(
            func.lower(func.trim(SidebarMenuSetting.menu_key)) == clean_menu_key,
            SidebarMenuSetting.entity_id == menu_row_entity_id_v1(session, clean_menu_key, local_fields=False),
        )
    ).scalar_one_or_none()
    if row is None:
        return False, "Menu não encontrado."
    try:
        menu_config = json.loads(row.menu_config or "{}")
    except json.JSONDecodeError:
        return False, "A configuração do menu está inválida."

    marked = {str(item or "").strip().lower() for item in enabled}
    off = {
        tab_key: actions
        for tab_key in dict.fromkeys(str(item or "").strip().lower() for item in tab_keys)
        if tab_key and (actions := [name for name, _ in LIST_ACTIONS if f"{tab_key}:{name}" not in marked])
    }
    if off:
        menu_config[LIST_ACTIONS_OFF_KEY] = off
    else:
        menu_config.pop(LIST_ACTIONS_OFF_KEY, None)
    row.menu_config = json.dumps(menu_config, ensure_ascii=False)
    session.commit()
    return True, ""
