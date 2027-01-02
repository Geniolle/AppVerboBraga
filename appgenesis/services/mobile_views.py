"""Menus e registos que o app mostra. Criar e editar: mobile_forms.py. docs/specs/api-app-v1.md

Parte sempre de resolve_actor_processes_v1, a mesma funcao da pagina do site: menus, abas, campos e registos
ja vem filtrados pelas funcoes e perfis. Aqui so se reduz mais (opcao Aplicativo) e se da forma ao JSON:
um valor so sai se o campo for visivel para esta pessoa neste registo.
"""

from __future__ import annotations

from typing import Any

from appgenesis.models import User
from appgenesis.services.access_filter import (
    HIDDEN_INACTIVE_RECORDS_KEY_V1,
    hidden_tab_keys_v1,
    resolve_menu_actions_v1,
)
from appgenesis.services.mobile_sessions import MobileActor
from appgenesis.services.mobile_settings import MAX_SHORTCUTS, is_site_only_menu_v1, list_columns_v1, mobile_options_v1
from appgenesis.services.nome_ordem import chave_ordem_nome_v1
from appgenesis.services.page import resolve_actor_processes_v1
from appgenesis.services.profile import (
    filter_process_fields_by_hidden_targets,
    get_hidden_process_targets_from_rules,
)
from appgenesis.services.query_tabs import QUERY_TABS_KEY

KIND_RECORDS = "registos"
KIND_SITE = "site"
# Tipos que o app desenha. Os outros vao com supported=False: o app mostra o rotulo e aponta para o site.
SUPPORTED_FIELD_TYPES = frozenset({
    "text", "nome", "longtext", "number", "email", "phone", "date", "time", "flag", "list",
})
MAX_PAGE_SIZE = 100


def _key(value: Any) -> str:
    return str(value or "").strip().lower()


# ###################################################################################
# (1) MENUS
# ###################################################################################
def _is_record_menu(setting: dict[str, Any]) -> bool:
    # Ha processos com registos sem o formato de lista (ex.: Ausencias).
    has_records = setting.get("is_list_process") or setting.get("uses_record_history")
    return bool(has_records) and _key(setting.get("key")) not in {"home", "meu_perfil"}


def _app_menu_settings(processes: dict[str, Any]) -> list[dict[str, Any]]:
    """Menus que a pessoa ve no site e que estao ligados ao app, pela ordem do app."""
    visible = {_key(key) for key in processes["visible_sidebar_menu_keys"]}
    rows = [
        setting for setting in processes["menu_context"]["sidebar_menu_settings"]
        if _key(setting.get("key")) in visible
        and not is_site_only_menu_v1(setting.get("key"))
        and mobile_options_v1(setting.get("menu_config"))["enabled"]
    ]
    # Ordem A a Z do nome, como no site (ordenar_menus_az_v1). A ordem manual do app deixou de valer.
    return sorted(rows, key=lambda setting: (chave_ordem_nome_v1(setting.get("label")), _key(setting.get("key"))))


def _load(session: Any, actor: MobileActor, *, include_records: bool) -> dict[str, Any]:
    return resolve_actor_processes_v1(
        session, actor.user_id, actor.login_email, actor.entity_id, include_records=include_records
    )


def app_record_menu_keys(session: Any, user_id: int, login_email: str, entity_id: int) -> set[str]:
    """Menus que esta pessoa abre no app. Os outros existem para ela só no site."""
    processes = resolve_actor_processes_v1(session, user_id, login_email, entity_id, include_records=False)
    return {_key(setting.get("key")) for setting in _app_menu_settings(processes) if _is_record_menu(setting)}


def list_app_menus(session: Any, actor: MobileActor) -> list[dict[str, Any]]:
    user = session.get(User, actor.user_id)
    menus: list[dict[str, Any]] = []
    shortcuts = 0
    for setting in _app_menu_settings(_load(session, actor, include_records=False)):
        options = mobile_options_v1(setting.get("menu_config"))
        # O limite vale tambem aqui: menus da entidade e menus partilhados podem somar mais atalhos.
        shortcut = options["shortcut"] and shortcuts < MAX_SHORTCUTS
        shortcuts += shortcut
        menu_key = _key(setting.get("key"))
        menus.append({
            "key": menu_key,
            "label": str(setting.get("label") or menu_key),
            "section": str(setting.get("sidebar_section_label") or ""),
            "icon": str((setting.get("menu_config") or {}).get("sidebar_icon") or ""),
            "kind": KIND_RECORDS if _is_record_menu(setting) else KIND_SITE,
            "view": options["view"],
            "shortcut": shortcut,
            "actions": sorted(resolve_menu_actions_v1(
                session, entity_id=actor.entity_id, user_system_type=getattr(user, "system_type", ""),
                menu_key=menu_key, user_id=actor.user_id,
            )),
        })
    return menus


# ###################################################################################
# (2) CAMPOS E ABAS
# ###################################################################################
def _repeated_field_keys(setting: dict[str, Any]) -> set[str]:
    return {
        _key(key)
        for rule in setting.get("process_quantity_fields") or [] if isinstance(rule, dict)
        for key in rule.get("repeated_field_keys") or []
    }


def _visible_fields(setting: dict[str, Any]) -> list[dict[str, Any]]:
    definitions = {
        _key(item.get("key")): item
        for list_key in ("process_field_options", "process_additional_fields")
        for item in setting.get(list_key) or [] if isinstance(item, dict)
    }
    repeated = _repeated_field_keys(setting)
    list_columns = {column["key"] for column in list_columns_v1(setting)}
    # Campos que a lista do app nao mostra: continuam na lista do site e no detalhe do registo.
    list_hidden = set(mobile_options_v1(setting.get("menu_config"))["list_hidden"])
    fields: dict[str, dict[str, Any]] = {}
    for row in setting.get("process_visible_field_rows") or []:
        key = _key(row.get("field_key")) if isinstance(row, dict) else ""
        definition = definitions.get(key)
        # Sem definicao: fora do Objeto do perfil. Falha fechada.
        if definition is None or key in fields:
            continue
        field_type = _key(definition.get("field_type")) or "text"
        if field_type in {"header", "group"}:
            continue
        fields[key] = {
            "key": key,
            "label": str(definition.get("label") or key),
            "type": field_type,
            "tab": _key(row.get("header_key")),
            # Sem colunas configuradas, a lista usa os campos pela ordem.
            "in_list": key not in list_hidden and (not list_columns or key in list_columns),
            # Grupos Multiplicar guardam os valores a parte: por agora veem-se no site.
            "supported": field_type in SUPPORTED_FIELD_TYPES and key not in repeated,
        }
    return list(fields.values())


def _tabs(setting: dict[str, Any], fields: list[dict[str, Any]]) -> list[dict[str, Any]]:
    labels = {
        _key(item.get("key")): str(item.get("label") or item.get("key"))
        for item in setting.get("process_additional_fields") or []
        if isinstance(item, dict) and _key(item.get("field_type")) == "header"
    }
    tabs = [
        {"key": key, "label": labels[key]} for key in dict.fromkeys(field["tab"] for field in fields) if key in labels
    ]
    visible_tabs = {tab["key"] for tab in tabs}
    field_keys = {field["key"] for field in fields}
    query_tabs = (setting.get("menu_config") or {}).get(QUERY_TABS_KEY) or []
    return tabs + [
        {"key": _key(tab.get("key")), "label": str(tab.get("label") or "")}
        for tab in query_tabs
        if isinstance(tab, dict) and _key(tab.get("source_section")) in visible_tabs
        # A aba diria quais os registos que cumprem a condicao: so para quem ve esse campo.
        and _key(tab.get("field_key")) in field_keys
    ]


# ###################################################################################
# (3) REGISTOS
# ###################################################################################
def _shown_keys(setting: dict[str, Any], fields: list[dict[str, Any]], record: dict[str, Any]) -> list[str]:
    # Campos subsequentes e campos ocultos pela funcao: decidem-se com os valores deste registo.
    hidden = get_hidden_process_targets_from_rules(setting.get("process_subsequent_fields"), record.get("values") or {})
    return filter_process_fields_by_hidden_targets(
        [field["key"] for field in fields], hidden, {field["key"]: field["tab"] for field in fields}
    )


def _in_tab(
    setting: dict[str, Any], fields: list[dict[str, Any]], tabs: list[dict[str, Any]], tab_key: str, record: dict[str, Any]
) -> bool:
    # Registo antigo sem aba: pertence a primeira.
    section = _key(record.get("section_key")) or (tabs[0]["key"] if tabs else "")
    query_tab = next(
        (tab for tab in (setting.get("menu_config") or {}).get(QUERY_TABS_KEY) or []
         if isinstance(tab, dict) and _key(tab.get("key")) == tab_key),
        None,
    )
    if query_tab is None:
        return section == tab_key
    field_key = _key(query_tab.get("field_key"))
    value = str((record.get("values") or {}).get(field_key) or "").strip()
    return (
        field_key in _shown_keys(setting, fields, record)
        and section == _key(query_tab.get("source_section"))
        and value.casefold() == str(query_tab.get("value") or "").strip().casefold()
    )


def _serialize_record(setting: dict[str, Any], fields: list[dict[str, Any]], record: dict[str, Any]) -> dict[str, Any]:
    values = record.get("values") or {}
    supported = {field["key"] for field in fields if field["supported"]}
    shown = [key for key in _shown_keys(setting, fields, record) if key in supported]
    return {
        "id": str(record.get("record_id") or ""),
        "tab": _key(record.get("section_key")),
        "state": _key(record.get("state")) or "ativo",
        "values": {key: str(values[key]) for key in shown if values.get(key) not in (None, "")},
    }


def _record_menu(session: Any, actor: MobileActor, menu_key: str) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    """(configuracao, registos) ou None: menu inexistente, sem acesso, fora do app ou sem registos proprios."""
    clean_menu_key = _key(menu_key)
    if is_site_only_menu_v1(clean_menu_key):
        return None
    processes = _load(session, actor, include_records=True)
    setting = next(
        (row for row in _app_menu_settings(processes) if _key(row.get("key")) == clean_menu_key and _is_record_menu(row)),
        None,
    )
    if setting is None:
        return None
    records = processes["process_maps"]["menu_process_history_map"].get(clean_menu_key) or []
    hidden = hidden_tab_keys_v1(session, entity_id=actor.entity_id, user_id=actor.user_id, menu_key=clean_menu_key)
    if HIDDEN_INACTIVE_RECORDS_KEY_V1 in hidden:
        setting["hide_inactive_records"] = True
    return setting, _without_profile_hidden(records, hidden)


def _without_profile_hidden(records: list[dict[str, Any]], hidden: frozenset[str]) -> list[dict[str, Any]]:
    """Mesma regra do site (page.py): sem abas ocultas e, com "Ocultar registos inativos", sem inativos."""
    if not hidden:
        return records
    hide_inactive = HIDDEN_INACTIVE_RECORDS_KEY_V1 in hidden
    return [
        row for row in records
        if _key(row.get("section_key")) not in hidden
        and not (hide_inactive and _key(row.get("state")) == "inativo")
    ]


def list_app_records(
    session: Any, actor: MobileActor, menu_key: str, *, tab: str = "", state: str = "", query: str = "",
    limit: int = 50, offset: int = 0,
) -> dict[str, Any] | None:
    from appgenesis.services.mobile_forms import list_create_tabs, list_record_actions  # mobile_forms usa este modulo

    loaded = _record_menu(session, actor, menu_key)
    if loaded is None:
        return None
    setting, records = loaded
    fields = _visible_fields(setting)
    tabs = _tabs(setting, fields)
    clean_tab, clean_state, needle = _key(tab), _key(state), str(query or "").strip().casefold()
    pairs = [
        (_serialize_record(setting, fields, record), record) for record in records
        if not clean_tab or _in_tab(setting, fields, tabs, clean_tab, record)
    ]
    # A pesquisa so ve o que a pessoa ve: corre depois de retirar os campos ocultos.
    pairs = [
        (row, record) for row, record in pairs
        if (not clean_state or row["state"] == clean_state)
        and (not needle or any(needle in value.casefold() for value in row["values"].values()))
    ]
    start, size = max(0, offset), max(1, min(limit, MAX_PAGE_SIZE))
    page = pairs[start:start + size]
    # As acoes de cada registo da pagina (ex.: eliminar, para a seleccao em massa no app).
    for row, record in page:
        row["actions"] = list_record_actions(session, actor, setting, record)
    return {
        "menu": {"key": _key(setting.get("key")), "label": str(setting.get("label") or "")},
        "tabs": tabs,
        # O app esconde o separador Inativos quando o perfil o oculta.
        "hide_inactive_records": bool(setting.get("hide_inactive_records")),
        "create_tabs": list_create_tabs(session, actor, setting),
        "fields": fields,
        "records": [row for row, _ in page],
        "total": len(pairs),
        "limit": size,
        "offset": start,
    }


def get_app_record(session: Any, actor: MobileActor, menu_key: str, record_id: str) -> dict[str, Any] | None:
    from appgenesis.services.mobile_forms import list_record_actions

    loaded = _record_menu(session, actor, menu_key)
    if loaded is None:
        return None
    setting, records = loaded
    record = next((row for row in records if str(row.get("record_id") or "") == record_id), None)
    if record is None:
        return None
    fields = _visible_fields(setting)
    return {
        "menu": {"key": _key(setting.get("key")), "label": str(setting.get("label") or "")},
        "fields": fields,
        "record": _serialize_record(setting, fields, record),
        "actions": list_record_actions(session, actor, setting, record),
    }


__all__ = ["MAX_PAGE_SIZE", "get_app_record", "list_app_menus", "list_app_records"]
