"""Opcao "Aplicativo" de cada menu: o que o app mostra e como. docs/specs/api-app-v1.md

Vive em menu_config["mobile_app"] = {enabled, shortcut, order, view}. Sem nada gravado o menu nao aparece no
app. A opcao nunca da acesso: so escolhe, entre os menus que a pessoa ja ve no site, os que o app mostra.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, select

from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.models import SidebarMenuSetting
from appgenesis.services.process_settings.normalizers import menu_row_entity_id_v1, resolve_menu_key_alias

MOBILE_APP_KEY = "mobile_app"
VIEW_LIST = "lista"
VIEW_CALENDAR = "calendario"
MOBILE_VIEWS = ((VIEW_CALENDAR, "Calendário"), (VIEW_LIST, "Lista"))
MAX_SHORTCUTS = 2
MAX_ORDER = 999
# Configuracao e administracao fazem-se so no site: nunca vao para o app, seja qual for o perfil.
SITE_ONLY_MENU_KEYS = frozenset({
    "administrativo", "empresa", "sessoes", "perfil", "perfil_de_autorizacao", "funcoes_administrativas",
})


def is_site_only_menu_v1(menu_key: Any) -> bool:
    return resolve_menu_key_alias(menu_key) in SITE_ONLY_MENU_KEYS


# ###################################################################################
# (1) LER
# ###################################################################################
def mobile_options_v1(menu_config: Any) -> dict[str, Any]:
    stored = menu_config.get(MOBILE_APP_KEY) if isinstance(menu_config, dict) else None
    stored = stored if isinstance(stored, dict) else {}
    order = str(stored.get("order") or "")
    enabled = stored.get("enabled") is True
    return {
        "enabled": enabled,
        "shortcut": enabled and stored.get("shortcut") is True,
        "order": min(int(order), MAX_ORDER) if order.isascii() and order.isdigit() else MAX_ORDER,
        "view": VIEW_CALENDAR if stored.get("view") == VIEW_CALENDAR else VIEW_LIST,
    }


def mobile_settings_editor_v1(setting: dict[str, Any] | None, entity_id: int | None) -> dict[str, Any] | None:
    """Valores do formulario em Definicoes, ou None se este menu nao se configura aqui."""
    if (
        not setting
        or entity_id is None
        or is_site_only_menu_v1(setting.get("key"))
        or setting.get("owner_entity_id") != int(entity_id)
    ):
        return None
    options = mobile_options_v1(setting.get("menu_config"))
    return {
        **options,
        "order": "" if options["order"] == MAX_ORDER else options["order"],
        "has_date": _has_date_field(setting.get("menu_config")),
        "views": MOBILE_VIEWS,
        "max_shortcuts": MAX_SHORTCUTS,
    }


def _has_date_field(menu_config: Any) -> bool:
    fields = menu_config.get("additional_fields") if isinstance(menu_config, dict) else None
    return any(isinstance(field, dict) and field.get("field_type") == "date" for field in fields or [])


# ###################################################################################
# (2) GRAVAR (Definicoes)
# ###################################################################################
def update_mobile_app_settings_v1(
    session: Any, menu_key: str, *, entity_id: int | None, enabled: bool, shortcut: bool, order: Any, view: str
) -> tuple[bool, str]:
    clean_menu_key = resolve_menu_key_alias(menu_key)
    if is_site_only_menu_v1(clean_menu_key):
        return False, "Este menu é só do site e não pode aparecer no aplicativo."
    row_entity_id = menu_row_entity_id_v1(session, clean_menu_key)
    if row_entity_id is None:
        return False, "Menu não encontrado."
    if entity_id is None or int(row_entity_id) != int(entity_id):
        return False, "Este menu é partilhado: só a entidade que o criou define o aplicativo."
    row = session.scalar(
        select(SidebarMenuSetting).where(
            func.lower(func.trim(SidebarMenuSetting.menu_key)) == clean_menu_key,
            SidebarMenuSetting.entity_id == int(entity_id),
        )
    )
    try:
        menu_config = json.loads(row.menu_config or "{}")
    except json.JSONDecodeError:
        return False, "A configuração do menu está inválida."

    clean_order = str(order or "").strip()
    if clean_order and not (clean_order.isascii() and clean_order.isdigit() and 1 <= int(clean_order) <= MAX_ORDER):
        return False, f"A ordem deve ser um número entre 1 e {MAX_ORDER}."
    if view not in dict(MOBILE_VIEWS):
        return False, "Escolha como mostrar os registos."
    if enabled and view == VIEW_CALENDAR and not _has_date_field(menu_config):
        return False, "Para mostrar em calendário, o menu precisa de um campo de data."
    if enabled and shortcut:
        others = [
            str(item.get("label") or item.get("key"))
            for item in get_sidebar_menu_settings(session, active_entity_id=int(entity_id))
            if item.get("key") != clean_menu_key and item.get("is_active") and not item.get("is_deleted")
            and mobile_options_v1(item.get("menu_config"))["shortcut"]
        ]
        if len(others) >= MAX_SHORTCUTS:
            return False, f"Já existem {MAX_SHORTCUTS} atalhos: {', '.join(others)}. Retire um primeiro."

    if enabled:
        menu_config[MOBILE_APP_KEY] = {
            "enabled": True,
            "shortcut": bool(shortcut),
            "order": int(clean_order) if clean_order else MAX_ORDER,
            "view": view,
        }
    else:
        menu_config.pop(MOBILE_APP_KEY, None)
    row.menu_config = json.dumps(menu_config, ensure_ascii=False)
    session.commit()
    return True, ""


__all__ = [
    "MAX_SHORTCUTS",
    "MOBILE_APP_KEY",
    "SITE_ONLY_MENU_KEYS",
    "is_site_only_menu_v1",
    "mobile_options_v1",
    "mobile_settings_editor_v1",
    "update_mobile_app_settings_v1",
]
