"""Opcao "Aplicativo" de cada menu: o que o app mostra e como. docs/specs/api-app-v1.md

Vive em menu_config["mobile_app"] = {enabled, shortcut, order, view, list_hidden}. Sem nada gravado o menu nao aparece no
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
# Aviso do suporte no telemóvel: fica no menu Serviços e suporte (docs/specs/notificacoes-push-v1.md).
MOBILE_SUPPORT_KEY = "mobile_support_notice"
SUPPORT_MENU_KEY = "servicos_e_suporte"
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
        "list_hidden": _field_keys(stored.get("list_hidden")),
    }


def _field_keys(values: Any) -> list[str]:
    keys = (str(value or "").strip().lower() for value in values) if isinstance(values, (list, tuple, set)) else ()
    return sorted({key for key in keys if key})


def list_columns_v1(setting: dict[str, Any] | None) -> list[dict[str, str]]:
    """Campos com Exibir na lista: sao os que a lista do app pode mostrar."""
    return [
        {"key": str(column["field_key"]).strip().lower(), "label": str(column.get("label") or column["field_key"])}
        for column in (setting or {}).get("process_list_columns") or []
        if isinstance(column, dict) and column.get("source_kind") == "field" and column.get("field_key")
    ]


def support_notice_options_v1(menu_config: Any) -> dict[str, Any]:
    """Aviso do suporte: ligado ou não, e as chaves das funções que recebem as respostas da Genesis."""
    stored = menu_config.get(MOBILE_SUPPORT_KEY) if isinstance(menu_config, dict) else None
    stored = stored if isinstance(stored, dict) else {}
    recipients = stored.get("recipients")
    return {
        "enabled": stored.get("enabled") is True,
        "recipients": [str(key) for key in recipients] if isinstance(recipients, list) else [],
    }


def _clean_function_keys(values: Any) -> list[str]:
    keys = {str(value or "").strip().lower() for value in (values or [])}
    return sorted(key for key in keys if key and key.replace("_", "").isalnum())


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
    is_support = resolve_menu_key_alias(setting.get("key")) == SUPPORT_MENU_KEY
    return {
        **options,
        "order": "" if options["order"] == MAX_ORDER else options["order"],
        "has_date": _has_date_field(setting.get("menu_config")),
        "views": MOBILE_VIEWS,
        "list_columns": [
            {**column, "shown": column["key"] not in options["list_hidden"]} for column in list_columns_v1(setting)
        ],
        "max_shortcuts": MAX_SHORTCUTS,
        "is_support": is_support,
        "support_notice": support_notice_options_v1(setting.get("menu_config")),
        "functions": _entity_functions(int(entity_id)) if is_support else [],
    }


def _entity_functions(entity_id: int) -> list[dict[str, str]]:
    """Funções da entidade, para escolher quem recebe o aviso do suporte."""
    from appgenesis.admin_subprocesses.registry import FUNCTIONS_ADMIN_CONFIG
    from appgenesis.admin_subprocesses.repositories.functions_repository import FunctionsAdminRepository
    from appgenesis.db.session import SessionLocal

    with SessionLocal() as session:
        rows = FunctionsAdminRepository(FUNCTIONS_ADMIN_CONFIG).list_rows(session, context={"entity_id": entity_id})
    return [{"key": row["key"], "label": row["label"]} for row in rows if row.get("key") and row.get("status") == "ativo"]


def _has_date_field(menu_config: Any) -> bool:
    fields = menu_config.get("additional_fields") if isinstance(menu_config, dict) else None
    return any(isinstance(field, dict) and field.get("field_type") == "date" for field in fields or [])


# ###################################################################################
# (2) GRAVAR (Definicoes)
# ###################################################################################
def update_mobile_app_settings_v1(
    session: Any, menu_key: str, *, entity_id: int | None, enabled: bool, shortcut: bool, order: Any, view: str,
    support_notice_enabled: bool = False, support_recipients: Any = (),
    list_fields: Any = None,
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
    # None: o pedido nao trouxe a escolha dos campos, fica a que esta gravada.
    list_hidden = mobile_options_v1(menu_config)["list_hidden"]
    settings = get_sidebar_menu_settings(session, active_entity_id=int(entity_id)) if enabled else []
    if enabled and list_fields is not None:
        setting = next((item for item in settings if item.get("key") == clean_menu_key), None)
        columns = [column["key"] for column in list_columns_v1(setting)]
        list_hidden = [key for key in columns if key not in _field_keys(list_fields)]
        if columns and len(list_hidden) == len(columns):
            return False, "Escolha pelo menos um campo para a lista do aplicativo."
    if enabled and shortcut:
        others = [
            str(item.get("label") or item.get("key"))
            for item in settings
            if item.get("key") != clean_menu_key and item.get("is_active") and not item.get("is_deleted")
            and mobile_options_v1(item.get("menu_config"))["shortcut"]
        ]
        if len(others) >= MAX_SHORTCUTS:
            return False, f"Já existem {MAX_SHORTCUTS} atalhos: {', '.join(others)}. Retire um primeiro."

    if clean_menu_key == SUPPORT_MENU_KEY:
        menu_config[MOBILE_SUPPORT_KEY] = {
            "enabled": bool(support_notice_enabled),
            "recipients": _clean_function_keys(support_recipients),
        }
    if enabled:
        menu_config[MOBILE_APP_KEY] = {
            "enabled": True,
            "shortcut": bool(shortcut),
            "order": int(clean_order) if clean_order else MAX_ORDER,
            "view": view,
            **({"list_hidden": list_hidden} if list_hidden else {}),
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
    "list_columns_v1",
    "mobile_options_v1",
    "mobile_settings_editor_v1",
    "support_notice_options_v1",
    "update_mobile_app_settings_v1",
]
