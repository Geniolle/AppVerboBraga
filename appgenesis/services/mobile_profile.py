"""Meus dados no app: as mesmas abas, campos e regras do site. docs/specs/api-app-v1.md

Quem grava e personal_profile_save.py, o servico do site, que trata um campo em falta como vazio. Por isso
parte-se sempre de tudo o que esta gravado e junta-se so o que a pessoa mudou.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from starlette.datastructures import FormData

from appgenesis.menu_settings import MENU_MEU_PERFIL_KEY, get_sidebar_menu_settings, resolve_menu_key_alias
from appgenesis.models import User
from appgenesis.services.access_filter import resolve_menu_actions_v1
from appgenesis.services.contactos_view import is_contactos_admin_item
from appgenesis.services.department_memberships import split_department_rule_keys
from appgenesis.services.mobile_forms import (
    MobileFormError,
    _apply_changes,
    _clean,
    _denied,
    _form_fields,
    _option_items,
    _refused,
)
from appgenesis.services.mobile_sessions import MobileActor
from appgenesis.services.mobile_views import _key, _load, _tabs, _visible_fields
from appgenesis.services.personal_profile_save import (
    MEU_PERFIL_BUILTIN_DUPLICATE_LABELS,
    save_personal_profile_v1,
)
from appgenesis.services.phone_country import list_phone_country_options
from appgenesis.services.process_field_rules import _normalize_process_quantity_rules
from appgenesis.services.profile import (
    build_menu_process_quantity_storage_key,
    get_hidden_process_targets_from_rules,
    get_user_personal_data,
    parse_menu_process_quantity_values,
    resolve_meu_perfil_builtin_duplicate_field_key,
)
from appgenesis.services.request_cache import bypass_request_cache

# Campos fixos que a pessoa altera (tipo e tamanho da coluna). Os outros campos fixos sao so para ver.
_BUILTIN_FIELDS: dict[str, dict[str, Any]] = {
    "nome": {"field_type": "nome", "size": "200", "is_required": True},
    "telefone": {"field_type": "phone", "size": "30", "is_required": True},
    "email": {"field_type": "email", "size": "150", "is_required": True},
    "data_nascimento": {"field_type": "date", "is_required": True},
    "autorizacao_whatsapp": {"field_type": "flag"},
}
_TRUE = {"1", "true", "sim", "yes", "on"}
_DEFAULT_SIZE = "30"
_ROW_ID = "_id"
_MAX_ROWS = 50


# ###################################################################################
# (1) CONFIGURACAO E VALORES GRAVADOS
# ###################################################################################
@dataclass(frozen=True)
class _Profile:
    setting: dict[str, Any]
    stored: dict[str, str]
    rules: list[dict[str, Any]]
    # {regra: linhas gravadas}; cada linha traz _id para o app dizer qual mudou.
    rows: dict[str, list[dict[str, str]]]
    can_edit: bool


def _app_setting(setting: dict[str, Any], *, can_edit: bool) -> dict[str, Any]:
    """A configuracao de Meus dados com o que o site sabe por fora dela: tipo dos campos fixos e o que e so leitura."""
    labels = {_key(item.get("key")): item.get("label") for item in setting.get("process_field_options") or []}

    def _definition(item: dict[str, Any]) -> dict[str, Any]:
        key = _key(item.get("key"))
        fixed = _BUILTIN_FIELDS.get(key)
        merged = {name: value for name, value in item.items() if value not in (None, "")}
        merged.update(fixed or {})
        if not can_edit or is_contactos_admin_item(item) or (fixed is None and not key.startswith("custom_")):
            merged["object_readonly"] = True
        return merged

    def _row(row: dict[str, Any]) -> dict[str, Any]:
        # Campo personalizado igual a um campo fixo (ex.: outro "Telefone"): vale o fixo, como no site.
        key = _key(row.get("field_key"))
        fixed_key = resolve_meu_perfil_builtin_duplicate_field_key(
            key, labels.get(key, ""), MEU_PERFIL_BUILTIN_DUPLICATE_LABELS
        )
        return {**row, "field_key": fixed_key or key}

    return {
        **setting,
        **{
            name: [
                # Sem tamanho, a gravacao corta aos 30: o app nao deixa escrever mais.
                {**({"size": _DEFAULT_SIZE} if name == "process_additional_fields" else {}), **_definition(item)}
                for item in setting.get(name) or [] if isinstance(item, dict)
            ]
            for name in ("process_field_options", "process_additional_fields")
        },
        "process_visible_field_rows": [
            _row(row) for row in setting.get("process_visible_field_rows") or [] if isinstance(row, dict)
        ],
    }


def _stored_values(session: Any, actor: MobileActor, setting: dict[str, Any]) -> dict[str, str]:
    data = get_user_personal_data(session, actor.user_id, selected_entity_id=actor.entity_id)
    fixed = {
        "nome": data["full_name"], "telefone": data["primary_phone"], "email": data["login_email"],
        "pais": data["country"], "data_nascimento": data.get("birth_date_iso") or "",
        "autorizacao_whatsapp": "1" if data["whatsapp_notice_opt_in_raw"] else "0",
        "whatsapp": data["whatsapp_verification_status"], "conta": data["account_status"],
        "estado_membro": data["member_status"], "colaborador": data["is_collaborator"],
        "entidades": data["entities"], "ultima_verificacao_whatsapp": data["whatsapp_last_check_at"],
        "detalhe_verificacao": data["whatsapp_last_error"],
    }
    values = {key: "" if value == "-" else str(value or "") for key, value in fixed.items()}
    values.update({key: str(value or "") for key, value in data["custom_fields"].items()})
    return _with_flags(setting, values)


def _with_flags(setting: dict[str, Any], values: dict[str, str]) -> dict[str, str]:
    # Valores antigos ("true", "sim") contam como ligado; a gravacao so reconhece "1".
    flags = {
        _key(item.get("key")) for item in setting.get("process_additional_fields") or []
        if isinstance(item, dict) and _key(item.get("field_type")) == "flag"
    }
    return {
        key: ("1" if value.strip().lower() in _TRUE else "0") if key in flags else value
        for key, value in values.items()
    }


def _load_profile(session: Any, actor: MobileActor) -> _Profile:
    processes = _load(session, actor, include_records=True)
    setting = next(
        (row for row in processes["menu_context"]["sidebar_menu_settings"]
         if resolve_menu_key_alias(row.get("key")) == MENU_MEU_PERFIL_KEY),
        None,
    )
    visible = {resolve_menu_key_alias(key) for key in processes["visible_sidebar_menu_keys"]}
    if setting is None or MENU_MEU_PERFIL_KEY not in visible:
        raise MobileFormError(403, "SEM_PERMISSAO", "Sem permissão para ver os seus dados no aplicativo.")
    user = session.get(User, actor.user_id)
    can_edit = "editar" in resolve_menu_actions_v1(
        session, entity_id=actor.entity_id, user_system_type=getattr(user, "system_type", ""),
        menu_key=MENU_MEU_PERFIL_KEY, user_id=actor.user_id,
    )
    maps = processes["process_maps"]
    from_departments = maps["menu_process_quantity_values_map"].get(MENU_MEU_PERFIL_KEY) or {}
    rules = _normalize_process_quantity_rules(setting.get("process_quantity_fields"))
    rows: dict[str, list[dict[str, str]]] = {}
    for rule in rules:
        if rule["read_only_source"]:
            rows[rule["key"]] = [
                {**row, _ROW_ID: str(row["membership_id"])} for row in from_departments.get(rule["key"]) or []
            ]
            continue
        storage_key = build_menu_process_quantity_storage_key(MENU_MEU_PERFIL_KEY, rule["key"])
        saved = parse_menu_process_quantity_values(maps["actor_profile_fields"].get(storage_key))
        rows[rule["key"]] = [{**row, _ROW_ID: str(index)} for index, row in enumerate(saved, start=1)]
    return _Profile(
        _app_setting(setting, can_edit=can_edit), _stored_values(session, actor, setting), rules, rows, can_edit
    )


# ###################################################################################
# (2) GRUPOS MULTIPLICAR (ex.: filhos, departamentos)
# ###################################################################################
def _repeated(profile: _Profile) -> set[str]:
    return {key for rule in profile.rules for key in rule["repeated_field_keys"]}


def _group_keys(profile: _Profile, rule: dict[str, Any], hidden: set[str]) -> list[str]:
    """Campos do grupo que se mostram; vazio = grupo escondido pelas regras."""
    keys = rule["repeated_field_keys"]
    if rule["read_only_source"]:
        # Departamentos: um campo escondido sai sozinho; o primeiro esconde o grupo.
        return [] if keys[0] in hidden else [key for key in keys if key not in hidden]
    return [] if set(keys) & hidden else list(keys)


def _group_tab(profile: _Profile, rule: dict[str, Any]) -> str:
    tabs = {field["key"]: field["tab"] for field in _visible_fields(profile.setting)}
    return next((tabs[key] for key in rule["repeated_field_keys"] if key in tabs), rule["header_key"])


def _link_key(profile: _Profile, rule: dict[str, Any]) -> str:
    """Campo da ligacao de escala (4.o do contrato dos departamentos); vazio se o grupo nao o tem."""
    if not rule["read_only_source"]:
        return ""
    contract, _ = split_department_rule_keys(
        rule["repeated_field_keys"], profile.setting.get("process_additional_fields")
    )
    return contract[3] if len(contract) > 3 else ""


def _link_people(definition: dict[str, Any], row: dict[str, str]) -> dict[str, str]:
    """{nome: id} das pessoas que servem no departamento da linha. Dois nomes iguais ficam distintos."""
    people: dict[str, str] = {}
    for item in _option_items(definition):
        if row.get("department_id") in str(item.get("departments") or "").split(","):
            name = item["name"] if item["name"] not in people else f"{item['name']} ({item['value']})"
            people[name] = str(item.get("value") or "")
    return people


def _row_setting(profile: _Profile, rule: dict[str, Any], keys: list[str], row: dict[str, str]) -> dict[str, Any]:
    """Uma linha do grupo como um formulario so com os campos dela: serve o desenho e a validacao dos outros campos."""
    contract, _ = split_department_rule_keys(
        rule["repeated_field_keys"], profile.setting.get("process_additional_fields")
    )
    link_key = _link_key(profile, rule)

    def _definition(item: dict[str, Any]) -> dict[str, Any]:
        key = _key(item.get("key"))
        locked = key in rule["read_only_fields"]
        if rule["read_only_source"]:
            # A pessoa so altera a disponibilidade e a ligacao; o resto e do lider, em Contactos.
            locked = locked or key not in contract[2:4]
            if key == link_key:
                people = _link_people(item, row)
                item = {**item, "resolved_list_options": [{"value": name, "label": name} for name in people]}
                locked = locked or not people
        return {**item, "object_readonly": True} if locked else item

    return {
        name: [_definition(item) for item in profile.setting.get(name) or [] if _key(item.get("key")) in keys]
        for name in ("process_field_options", "process_additional_fields")
    } | {"process_visible_field_rows": [{"field_key": key, "header_key": ""} for key in keys]}


def _row_count(profile: _Profile, rule: dict[str, Any], values: dict[str, str], hidden: set[str]) -> int | None:
    """Numero de linhas mandado pelo campo de quantidade; None = a pessoa acrescenta e retira."""
    if rule["read_only_source"]:
        return len(profile.rows[rule["key"]])
    field = next(
        (field for field in _visible_fields(profile.setting) if field["key"] == rule["quantity_field_key"]), None
    )
    if field is None or {field["key"], field["tab"]} & hidden:
        return None
    raw = values.get(field["key"], "").strip()
    count = min(int(raw), rule["max_items"]) if raw.isascii() and raw.isdigit() else 0
    # Linhas gravadas acima do numero continuam a ver-se: so a pessoa as limpa.
    return max(count, len(profile.rows[rule["key"]]))


def _groups(profile: _Profile, tab: str, values: dict[str, str]) -> list[dict[str, Any]]:
    hidden = get_hidden_process_targets_from_rules(profile.setting.get("process_subsequent_fields"), values)
    labels = {field["key"]: field["label"] for field in _visible_fields(profile.setting)}
    groups = []
    for rule in profile.rules:
        keys = _group_keys(profile, rule, hidden)
        if _group_tab(profile, rule) != tab or not keys:
            continue

        def _fields(row: dict[str, str]) -> list[dict[str, Any]]:
            stored = {key: row.get(key, "") for key in keys}
            return _form_fields(_row_setting(profile, rule, keys, row), "", dict(stored), stored, creating=False)

        blank = _fields({})
        if not blank:
            continue
        groups.append({
            "key": rule["key"], "label": rule["label"], "item_label": rule["item_label"],
            "count": _row_count(profile, rule, values, hidden), "max": rule["max_items"],
            "quantity_label": labels.get(rule["quantity_field_key"], ""),
            "can_add": profile.can_edit and not rule["read_only_source"],
            "rows": [{"id": row[_ROW_ID], "fields": _fields(row)} for row in profile.rows[rule["key"]]],
            "blank": blank,
        })
    return groups


def _group_payload(
    profile: _Profile, rule: dict[str, Any], keys: list[str], sent: list[dict[str, Any]]
) -> list[dict[str, str]]:
    """Linhas a gravar: as que a pessoa enviou, por cima do que ja estava em cada uma."""
    stored_by_id = {row[_ROW_ID]: row for row in profile.rows[rule["key"]]}
    if len(sent) > min(rule["max_items"], _MAX_ROWS) and len(sent) > len(stored_by_id):
        raise _refused(f"{rule['label']}: no máximo {rule['max_items']}.")
    from_departments, link_key = bool(rule["read_only_source"]), _link_key(profile, rule)
    seen: set[str] = set()
    result = []
    for number, item in enumerate(sent, start=1):
        row_id = str(item.get("id") or "")
        row = stored_by_id.get(row_id)
        if row_id in seen or (row is None and (row_id or from_departments)):
            raise _refused("Os dados mudaram entretanto. Volte a abrir o formulário e tente de novo.")
        row = row or {}
        setting = _row_setting(profile, rule, keys, row)
        fields, current = _apply_changes(
            setting, "", {key: row.get(key, "") for key in keys}, item.get("values") or {}, creating=False
        )
        missing = [
            field["label"] for field in fields if field["editable"] and field["required"] and not current.get(field["key"])
        ]
        # Linha toda vazia num grupo com numero de linhas: e assim que se limpa.
        blank = bool(rule["quantity_field_key"]) and not any(current.get(field["key"]) for field in fields)
        if missing and not blank:
            raise _refused(f"{rule['label']} {number}: falta preencher {', '.join(missing)}.")
        merged = {**{key: value for key, value in row.items() if key != _ROW_ID}, **current}
        if link_key:
            merged[link_key] = _link_id(profile, link_key, row, merged.get(link_key, ""))
        if row_id:
            seen.add(row_id)
        result.append(merged)
    return result


def _link_id(profile: _Profile, link_key: str, row: dict[str, str], name: str) -> str:
    if name == row.get(link_key, ""):
        return row.get("scale_link_id", "")
    definition = next(
        (item for item in profile.setting.get("process_field_options") or [] if _key(item.get("key")) == link_key), {}
    )
    return _link_people(definition, row).get(name, "")


# ###################################################################################
# (3) O QUE O APP PEDE
# ###################################################################################
def _shown_tabs(profile: _Profile, values: dict[str, str]) -> list[dict[str, Any]]:
    """Abas com alguma coisa para ver com estes valores."""
    setting = profile.setting
    hidden = get_hidden_process_targets_from_rules(setting.get("process_subsequent_fields"), values)
    repeated = _repeated(profile)
    grouped = {key for rule in profile.rules for key in _group_keys(profile, rule, hidden)}
    fields = [
        field for field in _visible_fields(setting)
        if field["tab"] not in hidden and field["key"] not in hidden
        and (field["key"] not in repeated or field["key"] in grouped)
    ]
    # Configuracao sem abas: um formulario so.
    return _tabs(setting, fields) or [{"key": "", "label": str(setting.get("label") or "")}]


def _tab_fields(profile: _Profile, fields: list[dict[str, Any]]) -> list[dict[str, Any]]:
    repeated = _repeated(profile)
    counters = {rule["quantity_field_key"] for rule in profile.rules}
    return [
        {**field, "refresh": field["refresh"] or field["key"] in counters}
        for field in fields if field["key"] not in repeated
    ]


def get_app_profile_form(
    session: Any, actor: MobileActor, *, tab: str = "", values: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Uma aba de Meus dados. `values`: o que a pessoa ja mudou e ainda nao gravou."""
    profile = _load_profile(session, actor)
    visible = {field["key"] for field in _visible_fields(profile.setting)} - _repeated(profile)
    current = dict(profile.stored)
    current.update({key: value for key, value in _clean(values or {}).items() if key in visible})
    tabs = _shown_tabs(profile, current)
    # Uma aba pode deixar de se ver depois de gravar outra: abre-se a primeira.
    clean_tab = _key(tab) if _key(tab) in {item["key"] for item in tabs} else tabs[0]["key"]
    fields = _tab_fields(
        profile, _form_fields(profile.setting, clean_tab, current, profile.stored, creating=False)
    )
    return {
        "menu": {"key": MENU_MEU_PERFIL_KEY, "label": str(profile.setting.get("label") or "")},
        "tab": clean_tab,
        "tabs": tabs,
        "record_id": "",
        "fields": fields,
        "groups": _groups(profile, clean_tab, current),
        "site_only": False,
        "can_edit": profile.can_edit,
    }


def _checked_phone(phone: str, stored: dict[str, str]) -> tuple[str, str]:
    """(telefone, pais). O site escolhe o indicativo numa lista; aqui escreve-se."""
    if phone == stored["telefone"]:
        return phone, stored["pais"]
    clean = re.sub(r"[\s().-]", "", phone)
    if not re.fullmatch(r"\+[1-9]\d{7,14}", clean):
        raise _refused("Escreva o telefone com o indicativo do país, a começar por +.")

    def _country(number: str) -> dict[str, str]:
        found = [item for item in list_phone_country_options() if number.startswith(item["dial_code"])]
        return max(found, key=lambda item: len(item["dial_code"]), default={"label": "", "dial_code": ""})

    new = _country(clean)
    same = new["dial_code"] == _country("".join(stored["telefone"].split()))["dial_code"]
    return clean, stored["pais"] if same and stored["pais"] else new["label"] or stored["pais"]


def save_app_profile(
    session: Any, actor: MobileActor, *, tab: str, values: dict[str, Any], groups: dict[str, list[dict[str, Any]]]
) -> dict[str, Any]:
    """Grava uma aba. `values` e `groups`: so o que a pessoa mudou; tudo o resto segue com o valor gravado."""
    profile = _load_profile(session, actor)
    if not profile.can_edit:
        raise _denied()
    clean_tab = _key(tab)
    if set(_clean(values)) & _repeated(profile):
        raise _refused("O formulário mudou. Volte a abri-lo e tente de novo.")
    _, current = _apply_changes(profile.setting, clean_tab, profile.stored, values, creating=False)
    if clean_tab not in {item["key"] for item in _shown_tabs(profile, current)}:
        raise MobileFormError(404, "NAO_ENCONTRADO", "Aba não encontrada.")
    phone, country = _checked_phone(current["telefone"], profile.stored)
    hidden = get_hidden_process_targets_from_rules(profile.setting.get("process_subsequent_fields"), current)
    shown = {rule["key"]: _group_keys(profile, rule, hidden) for rule in profile.rules}
    if {key for key in groups if not shown.get(key)}:
        raise _refused("O formulário mudou. Volte a abri-lo e tente de novo.")

    # Gravar usa a configuracao completa, como o site: com a do perfil, apagava-se o que o perfil so esconde.
    with bypass_request_cache():
        settings = get_sidebar_menu_settings(session, active_entity_id=actor.entity_id)
        full = next((row for row in settings if resolve_menu_key_alias(row.get("key")) == MENU_MEU_PERFIL_KEY), {})
        items = [
            ("profile_section", clean_tab), ("full_name", current["nome"]), ("primary_phone", phone),
            ("login_email", current["email"]), ("country", country), ("birth_date", current["data_nascimento"]),
            ("whatsapp_notice_opt_in", current["autorizacao_whatsapp"]),
        ]
        items += [
            (f"custom_field__{key}", value)
            for key, value in _with_flags(full, current).items() if key.startswith("custom_")
        ]
        for rule in profile.rules:
            if rule["key"] in groups:
                rows = _group_payload(profile, rule, shown[rule["key"]], groups[rule["key"]])
            elif rule["read_only_source"]:
                continue  # sem mudancas nos departamentos nao se toca neles
            else:
                rows = [
                    {key: value for key, value in row.items() if key != _ROW_ID}
                    for row in profile.rows[rule["key"]]
                ]
            items.append((f"process_quantity_payload__{rule['key']}", json.dumps(rows, ensure_ascii=False)))
        try:
            result = save_personal_profile_v1(
                session, user_id=actor.user_id, entity_id=actor.entity_id,
                submitted_form=FormData(items), menu_settings=settings,
            )
        except (PermissionError, ValueError) as error:
            raise _refused(str(error)) from error
    if not result.ok:
        raise _refused(result.message)
    return {"status": "ok", "message": result.message, "user": {"name": result.full_name, "email": result.login_email}}


__all__ = ["get_app_profile_form", "save_app_profile"]
