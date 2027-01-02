"""Formularios e gravacao de registos no app. docs/specs/api-app-v1.md

O servidor decide tudo: campos, opcoes, obrigatorios e acoes. O app so desenha. Gravar passa sempre por
process_record_save.py, o mesmo servico do site; aqui juntam-se os valores que o app nao mostra, para nunca
se apagarem, e recusa-se o que o formulario do site tambem nao deixaria escolher.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.models import User
from appgenesis.services.access_filter import record_scope_for_menu_v1, resolve_menu_actions_v1
from appgenesis.services.contactos_view import is_contactos_view
from appgenesis.services.equipa_view import is_equipa_view
from appgenesis.services.expiry_records import deletable_while_active_v1
from appgenesis.services.list_actions import disabled_list_actions_v1
from appgenesis.services.mobile_sessions import MobileActor
from appgenesis.services.mobile_views import _key, _record_menu, _tabs, _visible_fields
from appgenesis.services.own_records_view import own_records_config
from appgenesis.services.process_field_rules import (
    _conditional_field_rule_met_v1,
    _normalize_process_field_required,
    _normalize_process_field_size,
    _normalize_process_quantity_rules,
    _parse_process_date_value,
)
from appgenesis.services.process_record_actions import record_action_reasons_v1
from appgenesis.services.process_record_save import (
    SaveResult,
    prepare_process_save_v1,
    required_action_v1,
    save_process_record_v1,
)
from appgenesis.services.process_records_service import get_process_record, uses_entity_records_v1
from appgenesis.services.profile import (
    get_hidden_process_targets_from_rules,
    get_readonly_process_targets_from_rules,
)
from appgenesis.services.query_tabs import QUERY_TABS_KEY
from appgenesis.services.request_cache import bypass_request_cache
from appgenesis.services.process_settings.additional_field_service import AUTO_FILL_INHERITED_V1
from appgenesis.services.system_fields import SYSTEM_FIELD_TYPES_V1

CREATE, UPDATE, STATE, DELETE = "create", "update", "toggle_status", "delete"
LONGTEXT_MAX = 20000


class MobileFormError(Exception):
    """Pedido recusado: o codigo decide o que o app faz; a mensagem e para a pessoa."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code, self.code, self.message = status_code, code, message


def _not_found() -> MobileFormError:
    return MobileFormError(404, "NAO_ENCONTRADO", "Registo não encontrado.")


def _denied() -> MobileFormError:
    return MobileFormError(403, "SEM_PERMISSAO", "Sem permissão para esta ação neste processo.")


def _refused(message: str) -> MobileFormError:
    return MobileFormError(422, "RECUSADO", message)


# ###################################################################################
# (1) MENU, REGISTO E ACOES
# ###################################################################################
@dataclass(frozen=True)
class _Menu:
    key: str
    setting: dict[str, Any]
    records: list[dict[str, Any]]
    tabs: list[dict[str, Any]]
    granted: frozenset[str]


def _writable_here(menu_key: str, setting: dict[str, Any]) -> bool:
    # Equipa e Contactos vivem noutras tabelas; sem registos partilhados, os dados sao da ficha da pessoa.
    if is_equipa_view(menu_key) or is_contactos_view(menu_key):
        return False
    return uses_entity_records_v1(menu_key, setting.get("menu_config"))


def _data_tabs(setting: dict[str, Any]) -> list[dict[str, Any]]:
    query_tabs = {
        _key(tab.get("key")) for tab in (setting.get("menu_config") or {}).get(QUERY_TABS_KEY) or []
        if isinstance(tab, dict)
    }
    return [tab for tab in _tabs(setting, _visible_fields(setting)) if tab["key"] not in query_tabs]


def _load_menu(session: Any, actor: MobileActor, menu_key: str) -> _Menu:
    loaded = _record_menu(session, actor, menu_key)
    if loaded is None:
        raise MobileFormError(404, "NAO_ENCONTRADO", "Menu não disponível no aplicativo.")
    setting, records = loaded
    return _build_menu(session, actor, setting, records)


def _build_menu(
    session: Any, actor: MobileActor, setting: dict[str, Any], records: list[dict[str, Any]]
) -> _Menu:
    clean_key = _key(setting.get("key"))
    granted: frozenset[str] = frozenset()
    if _writable_here(clean_key, setting):
        user = session.get(User, actor.user_id)
        granted = frozenset(resolve_menu_actions_v1(
            session, entity_id=actor.entity_id, user_system_type=getattr(user, "system_type", ""),
            menu_key=clean_key, user_id=actor.user_id,
        ))
    return _Menu(clean_key, setting, records, _data_tabs(setting), granted)


def _find_record(menu: _Menu, record_id: str) -> dict[str, Any]:
    # So os registos que a pessoa ve: os outros nao existem para ela.
    record = next((row for row in menu.records if str(row.get("record_id") or "") == record_id), None)
    if record is None:
        raise _not_found()
    return record


def _record_tab(menu: _Menu, record: dict[str, Any]) -> str:
    return _key(record.get("section_key")) or (menu.tabs[0]["key"] if menu.tabs else "")


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def record_vencido(record: dict[str, Any], today: date | None = None) -> bool:
    """Vencido: a data mais recente do registo já passou (hoje ainda conta como não vencido)."""
    today = today or datetime.now(ZoneInfo("Europe/Lisbon")).date()
    dates = [str(value) for value in (record.get("values") or {}).values() if _ISO_DATE.match(str(value or ""))]
    return bool(dates) and max(dates) < today.isoformat()


def _is_inherited(definition: dict[str, Any]) -> bool:
    return _key(definition.get("auto_fill")) == AUTO_FILL_INHERITED_V1


def _fillable(menu: _Menu, tab: str) -> bool:
    # Perfil com "criar" ou "editar", mas so com campos de leitura: o formulario abria vazio.
    definitions = _definitions(menu.setting)
    return any(
        not definition.get("object_readonly") and _key(definition.get("auto_fill")) in {"", AUTO_FILL_INHERITED_V1}
        and not isinstance(definition.get("auto_document_number"), dict)
        and definition.get("is_process_condition") is not True
        for field in _visible_fields(menu.setting)
        if field["tab"] == tab and field["type"] not in SYSTEM_FIELD_TYPES_V1
        for definition in [definitions.get(field["key"]) or {}]
    )


def _create_tabs(menu: _Menu) -> list[dict[str, Any]]:
    if "criar" not in menu.granted or own_records_config(menu.setting.get("menu_config")):
        return []
    return [tab for tab in menu.tabs if _fillable(menu, tab["key"])]


def _record_actions(session: Any, actor: MobileActor, menu: _Menu, record: dict[str, Any]) -> list[str]:
    tab = _record_tab(menu, record)
    if tab not in {item["key"] for item in menu.tabs}:
        return []
    off = disabled_list_actions_v1(menu.setting.get("menu_config"), tab)
    own = bool(own_records_config(menu.setting.get("menu_config")))
    scope = record_scope_for_menu_v1(
        session, entity_id=actor.entity_id, user_id=actor.user_id, menu_key=menu.key
    )

    def _allowed(action: str) -> bool:
        return not record_action_reasons_v1(
            action=action, menu_key=menu.key, menu_visible=True, granted_actions=menu.granted, record_scope=scope,
            record_owner_id=record.get("created_by_user_id"), user_id=actor.user_id,
            record_state=record.get("state"), section_key=tab, hidden_tabs=frozenset(),
            active_deletable=action == "eliminar" and deletable_while_active_v1(
                menu.setting.get("menu_config"), record.get("values") or {}
            ),
        )

    actions = []
    if "editar" not in off and _allowed("editar") and _fillable(menu, tab):
        actions.append("editar")
    if (
        not own and _allowed("editar") and menu.setting.get("process_record_state_enabled")
        and not menu.setting.get("process_record_state_field_hidden")
        and not menu.setting.get("process_record_state_field_readonly")
    ):
        actions.append("estado")
    # Registo vencido não se elimina: só enquanto a data mais recente ainda não passou.
    if not own and "eliminar" not in off and not record_vencido(record) and _allowed("eliminar"):
        actions.append("eliminar")
    return actions


# ###################################################################################
# (2) OPCOES DAS LISTAS (as mesmas de refreshDepartmentPeopleV2, no formulario do site)
# ###################################################################################
def _names(raw: Any) -> set[str]:
    return {name.strip().casefold() for name in str(raw or "").split(",") if name.strip()}


def _option_items(field: dict[str, Any]) -> list[dict[str, Any]]:
    # O site grava o rotulo da opcao, nao o value.
    items = [
        {**option, "name": str(option.get("label") or option.get("value") or "").strip()}
        for option in field.get("resolved_list_options") or [] if isinstance(option, dict)
    ]
    return [item for item in items if item["name"]]


def _list_options(
    field: dict[str, Any], definitions: dict[str, dict[str, Any]], shown: set[str], values: dict[str, str]
) -> list[str]:
    items = _option_items(field)
    department_keys = [key for key in field.get("department_field_keys") or [] if key in shown]
    if department_keys:
        chosen = {name for key in department_keys for name in _names(values.get(key))}
        people_keys = [key for key in field.get("person_field_keys") or [] if key in shown]
        assigned = {
            role
            for key in people_keys
            for person in _option_items(definitions.get(key) or {}) if person["name"] == values.get(key)
            for department, roles in (person.get("positions") or {}).items() if department.strip().casefold() in chosen
            for role in roles
        }
        wanted = {values[key] for key in field.get("role_field_keys") or [] if key in shown and values.get(key)}

        def _fits(item: dict[str, Any]) -> bool:
            if not _names(item.get("departments")) & chosen or (people_keys and item["name"] not in assigned):
                return False
            return not wanted or any(
                department.strip().casefold() in chosen and wanted & set(roles)
                for department, roles in (item.get("positions") or {}).items()
            )

        items = [item for item in items if _fits(item)]
    return list(dict.fromkeys(item["name"] for item in items))


# ###################################################################################
# (3) CAMPOS DO FORMULARIO
# ###################################################################################
def _definitions(setting: dict[str, Any]) -> dict[str, dict[str, Any]]:
    # process_field_options manda: e a lista que a gravacao usa.
    found: dict[str, dict[str, Any]] = {}
    for list_key in ("process_field_options", "process_additional_fields"):
        for item in setting.get(list_key) or []:
            if isinstance(item, dict) and _key(item.get("key")):
                key = _key(item.get("key"))
                found[key] = {**item, **found.get(key, {})}
    return found


def _refresh_keys(setting: dict[str, Any], definitions: dict[str, dict[str, Any]]) -> set[str]:
    """Campos que, ao mudar, mudam outros: o app volta a pedir o formulario."""
    keys = {
        _key(rule.get("trigger_field")) for rule in setting.get("process_subsequent_fields") or []
        if isinstance(rule, dict)
    }
    for field in definitions.values():
        for name in ("editable_when", "required_when", "visible_when"):
            if isinstance(field.get(name), dict):
                keys.add(_key(field[name].get("trigger_field")))
        for name in ("department_field_keys", "person_field_keys", "role_field_keys"):
            keys.update(_key(key) for key in field.get(name) or [])
    return keys - {""}


def _form_fields(
    setting: dict[str, Any], tab: str, values: dict[str, str], stored: dict[str, Any], *, creating: bool
) -> list[dict[str, Any]]:
    """Campos da aba, com o valor atual. Altera `values`: retira o que ja nao se ve ou ja nao e opcao."""
    definitions = _definitions(setting)
    fields = [field for field in _visible_fields(setting) if field["tab"] == tab]
    rules = setting.get("process_subsequent_fields")
    refresh = _refresh_keys(setting, definitions)
    if creating:
        for field in fields:
            definition = definitions.get(field["key"]) or {}
            options = _option_items(definition)
            # Quem serve num so departamento ja o tem escolhido, como no site.
            if (
                (_key(definition.get("list_source_type")) == "user_departments" or _is_inherited(definition))
                and len(options) == 1
                and field["key"] not in values and not definition.get("object_readonly")
            ):
                values[field["key"]] = options[0]["name"]
    # Uma lista pode perder o valor quando outra muda: repete ate nada mudar.
    for _ in range(4):
        submitted = {f"process_field__{key}": value for key, value in values.items()}
        hidden = get_hidden_process_targets_from_rules(rules, values)
        locked = get_readonly_process_targets_from_rules(rules, stored, values)
        shown = {
            field["key"] for field in fields
            if field["key"] not in hidden and field["tab"] not in hidden
            and (
                not (definitions.get(field["key"]) or {}).get("visible_when")
                or _conditional_field_rule_met_v1(definitions[field["key"]]["visible_when"], submitted)
            )
        }
        result, changed = [], False
        for field in fields:
            key, definition = field["key"], definitions.get(field["key"]) or {}
            field_type = field["type"]
            if key not in shown or field_type in SYSTEM_FIELD_TYPES_V1 or definition.get("is_process_condition") is True:
                continue
            editable = bool(
                field["supported"] and not definition.get("object_readonly") and key not in locked
                and (not _key(definition.get("auto_fill")) or (
                    _is_inherited(definition) and not stored.get(key)
                    and not (creating and len(_option_items(definition)) == 1)
                ))
                and not isinstance(definition.get("auto_document_number"), dict)
                and not (
                    definition.get("editable_when")
                    and not _conditional_field_rule_met_v1(definition["editable_when"], submitted)
                )
            )
            required = (
                _conditional_field_rule_met_v1(definition["required_when"], submitted)
                if definition.get("required_when")
                else _normalize_process_field_required(definition.get("is_required", definition.get("required")))
            )
            value = values.get(key, "")
            item: dict[str, Any] = {
                "key": key, "label": field["label"], "type": field_type, "supported": field["supported"],
                "editable": editable, "required": required and field_type != "flag",
                "refresh": key in refresh, "value": value if field["supported"] else "",
            }
            if field_type == "list" and field["supported"]:
                item["options"] = _list_options(definition, definitions, shown, values)
                item["multiple"] = _key(definition.get("button_style")) == "checkbox"
                saved = str(stored.get(key) or "")
                if editable and value and not _choice_ok(item, value):
                    context = [*(definition.get("department_field_keys") or []), *(definition.get("person_field_keys") or [])]
                    if value == saved and all(values.get(k, "") == str(stored.get(k) or "") for k in context):
                        # Um valor gravado que saiu da lista nao se perde ao editar o resto.
                        item["options"] = [*item["options"], value]
                    else:
                        values[key], item["value"], changed = "", "", True
            elif field_type == "longtext":
                item["max_length"] = LONGTEXT_MAX
            elif field_type not in {"date", "time", "flag"}:
                item["max_length"] = _normalize_process_field_size(definition.get("size"), field_type) or 255
            # Ao criar, o que ainda nao se pode preencher so ocupava espaco (exceto o que so o site preenche).
            if creating and not editable and not value and field["supported"]:
                continue
            result.append(item)
        if not changed:
            return result
    return result


def _choice_ok(item: dict[str, Any], value: str) -> bool:
    if value in item["options"]:
        return True
    # Os nomes das opcoes podem ter virgulas: so se separa nas listas de varias escolhas.
    return item["multiple"] and all(part.strip() in item["options"] for part in value.split(",") if part.strip())


def _check_values(fields: list[dict[str, Any]], sent: dict[str, str], stored: dict[str, Any]) -> None:
    """O que o formulario do site impede no browser; o servico de gravacao valida o resto."""
    by_key = {field["key"]: field for field in fields}
    for key, value in sent.items():
        field = by_key.get(key)
        if field is None or value == str(stored.get(key) or ""):
            continue
        if not field["editable"]:
            raise _refused(f"Sem permissão para alterar: {field['label']}.")
        if not value:
            continue
        field_type, valid = field["type"], True
        if field_type == "date":
            valid = len(value) == 10 and value[4] == "-" and _parse_process_date_value(value) is not None
        elif field_type == "time":
            hours, _, minutes = value.partition(":")
            valid = (
                len(value) == 5 and hours.isascii() and minutes.isascii() and hours.isdigit() and minutes.isdigit()
                and int(hours) < 24 and int(minutes) < 60
            )
        elif field_type == "number":
            try:
                valid = Decimal(value.replace(",", ".")).is_finite()
            except InvalidOperation:
                valid = False
        elif field_type == "email":
            name, _, domain = value.partition("@")
            valid = bool(name) and "." in domain and "@" not in domain and " " not in value
        elif field_type == "flag":
            valid = value in {"0", "1"}
        elif field_type == "list":
            valid = _choice_ok(field, value)
        if not valid:
            raise _refused(f"Valor inválido: {field['label']}.")
        if len(value) > field.get("max_length", LONGTEXT_MAX):
            raise _refused(f"Texto demasiado longo: {field['label']}.")


def _clean(values: dict[str, Any]) -> dict[str, str]:
    return {_key(key): str(value or "").strip() for key, value in values.items() if _key(key)}


def _stored_values(session: Any, actor: MobileActor, menu: _Menu, record: dict[str, Any]) -> dict[str, Any]:
    if own_records_config(menu.setting.get("menu_config")):
        # Vista: o registo esta noutro menu; aqui so se grava a resposta.
        return dict(record.get("values") or {})
    stored = get_process_record(
        session, entity_id=actor.entity_id, menu_key=menu.key, record_id=record.get("record_id")
    )
    if stored is None:
        raise _not_found()
    return dict(stored.get("values") or {})


def _apply_changes(
    setting: dict[str, Any], tab: str, stored: dict[str, Any], values: dict[str, Any], *, creating: bool
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """(campos da aba, todos os valores) depois de juntar ao gravado o que a pessoa mudou, ja validado."""
    sent = _clean(values)
    if set(sent) - {field["key"] for field in _visible_fields(setting)}:
        raise _refused("O formulário mudou. Volte a abri-lo e tente de novo.")
    while True:
        current = {key: str(value or "") for key, value in stored.items()}
        current.update(sent)
        before = dict(current)
        fields = _form_fields(setting, tab, current, stored, creating=creating)
        # O que nao esta no formulario nao conta, nem para decidir as regras dos outros campos.
        extra = set(sent) - {field["key"] for field in fields}
        if not extra:
            break
        sent = {key: value for key, value in sent.items() if key not in extra}
    _check_values(fields, {key: before[key] for key in sent}, stored)
    return fields, current


# ###################################################################################
# (4) O QUE O APP PEDE
# ###################################################################################
def list_create_tabs(session: Any, actor: MobileActor, setting: dict[str, Any]) -> list[dict[str, Any]]:
    """Abas onde esta pessoa pode criar um registo (vazio: sem botao "Novo")."""
    return _create_tabs(_build_menu(session, actor, setting, []))


def can_create_records(session: Any, actor: MobileActor, setting: dict[str, Any]) -> bool:
    """Ver antes de carregar os campos: este menu guarda registos e a pessoa pode cria-los."""
    return not own_records_config(setting.get("menu_config")) and "criar" in _build_menu(session, actor, setting, []).granted


def get_create_form(
    session: Any, actor: MobileActor, setting: dict[str, Any], *, tab: str = "", values: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Formulario de um registo novo a partir da configuracao ja filtrada da pagina, com ou sem app. Valida os valores."""
    menu = _build_menu(session, actor, setting, [])
    clean_tab, stored = _target(session, actor, menu, record_id="", tab=tab)
    fields, _ = _apply_changes(menu.setting, clean_tab, stored, values or {}, creating=True)
    return {"tab": clean_tab, "tabs": _create_tabs(menu), "fields": fields}


def list_record_actions(
    session: Any, actor: MobileActor, setting: dict[str, Any], record: dict[str, Any]
) -> list[str]:
    actions = _record_actions(session, actor, _build_menu(session, actor, setting, []), record)
    # "Os meus registos": a pessoa so responde, nao edita o registo.
    own = own_records_config(setting.get("menu_config"))
    return ["responder" if own and action == "editar" else action for action in actions]


def _target(
    session: Any, actor: MobileActor, menu: _Menu, *, record_id: str, tab: str
) -> tuple[str, dict[str, Any]]:
    """(aba, valores gravados) de um registo a editar ou de um novo; recusa se a pessoa nao puder."""
    if record_id:
        record = _find_record(menu, record_id)
        if "editar" not in _record_actions(session, actor, menu, record):
            raise _denied()
        return _record_tab(menu, record), _stored_values(session, actor, menu, record)
    tabs = [item["key"] for item in _create_tabs(menu)]
    if not tabs:
        raise _denied()
    clean_tab = _key(tab) or tabs[0]
    if clean_tab not in tabs:
        raise MobileFormError(404, "NAO_ENCONTRADO", "Aba não encontrada.")
    return clean_tab, {}


def get_app_form(
    session: Any, actor: MobileActor, menu_key: str, *, record_id: str = "", tab: str = "",
    values: dict[str, Any] | None = None,
) -> dict[str, Any]:
    menu = _load_menu(session, actor, menu_key)
    clean_tab, stored = _target(session, actor, menu, record_id=record_id, tab=tab)
    visible = {field["key"] for field in _visible_fields(menu.setting)}
    # O que a pessoa nao ve decide as regras com o valor gravado, mas nunca sai na resposta.
    current = {key: str(value or "") for key, value in stored.items()}
    current.update({key: value for key, value in _clean(values or {}).items() if key in visible})
    fields = _form_fields(menu.setting, clean_tab, current, stored, creating=not record_id)
    return {
        "menu": {"key": menu.key, "label": str(menu.setting.get("label") or "")},
        "tab": clean_tab,
        "tabs": [] if record_id else _create_tabs(menu),
        "record_id": record_id,
        "fields": fields,
        # Obrigatorio que o app nao sabe desenhar: este registo faz-se no site.
        "site_only": any(field["required"] and not field["supported"] for field in fields) and not record_id,
    }


def _write(
    session: Any, actor: MobileActor, menu: _Menu, *, action: str, tab: str, record_id: str, submitted: dict[str, str],
    stored: dict[str, Any] | None = None,
) -> SaveResult:
    if required_action_v1(action) not in menu.granted:
        raise _denied()
    # Gravar le sempre o estado real e a configuracao completa, como a rota do site.
    with bypass_request_cache():
        settings = get_sidebar_menu_settings(session, active_entity_id=actor.entity_id)
        setting = next((row for row in settings if _key(row.get("key")) == menu.key), None)
        if setting is None:
            raise _not_found()
        context = prepare_process_save_v1(
            session, process_setting=setting, menu_key=menu.key, section_key=tab, view_section_key=tab,
            history_action=action, entity_id=actor.entity_id, user_id=actor.user_id,
        )
        if isinstance(context, SaveResult):
            raise _refused(context.message)
        if context.history_action != action:
            # Menu sem historico: a gravacao passava a "criar".
            raise MobileFormError(409, "SO_NO_SITE", "Esta ação faz-se no site.")
        # Grupos Multiplicar: o app nao os mostra, por isso seguem como estao.
        for rule in _normalize_process_quantity_rules(setting.get("process_quantity_fields")):
            saved = (stored or {}).get(rule["key"])
            if saved:
                submitted[f"process_quantity_payload__{rule['key']}"] = (
                    saved if isinstance(saved, str) else json.dumps(saved)
                )
        result = save_process_record_v1(
            session=session, submitted=submitted, process_setting=context.process_setting, menu_key=menu.key,
            section_key=tab, section_field_keys=context.section_field_keys, history_action=action,
            record_id=record_id, entity_id=actor.entity_id, user_id=actor.user_id, menu_settings=settings,
        )
    if not result.ok:
        raise _refused(result.message)
    return result


def _answer(result: SaveResult) -> dict[str, Any]:
    return {"status": "ok", "message": result.message, "record_id": result.record_id}


def save_app_record(
    session: Any, actor: MobileActor, menu_key: str, *, record_id: str = "", tab: str = "", values: dict[str, Any],
) -> dict[str, Any]:
    """Criar (sem record_id) ou editar. `values`: so o que a pessoa mudou; o resto mantem o gravado."""
    menu = _load_menu(session, actor, menu_key)
    clean_tab, stored = _target(session, actor, menu, record_id=record_id, tab=tab)
    fields, current = _apply_changes(menu.setting, clean_tab, stored, values, creating=not record_id)
    if any(field["required"] and not field["supported"] for field in fields) and not record_id:
        raise MobileFormError(409, "SO_NO_SITE", "Este registo tem campos que só se preenchem no site.")
    # Campo que as regras esconderam: o formulario do site tambem nao o envia. O resto segue com o valor gravado.
    definitions = _definitions(menu.setting)
    dropped = {
        field["key"] for field in _visible_fields(menu.setting)
        if field["tab"] == clean_tab
        and not (definitions.get(field["key"]) or {}).get("object_readonly")
        and (definitions.get(field["key"]) or {}).get("is_process_condition") is not True
    } - {field["key"] for field in fields}
    submitted = {f"process_field__{key}": value for key, value in current.items() if key not in dropped}
    return _answer(_write(
        session, actor, menu, action=UPDATE if record_id else CREATE, tab=clean_tab, record_id=record_id,
        submitted=submitted, stored=stored,
    ))


def set_app_record_state(
    session: Any, actor: MobileActor, menu_key: str, record_id: str, state: str
) -> dict[str, Any]:
    menu = _load_menu(session, actor, menu_key)
    record = _find_record(menu, record_id)
    if "estado" not in _record_actions(session, actor, menu, record):
        raise _denied()
    return _answer(_write(
        session, actor, menu, action=STATE, tab=_record_tab(menu, record), record_id=record_id,
        submitted={"history_record_state": state},
    ))


def delete_app_record(session: Any, actor: MobileActor, menu_key: str, record_id: str) -> dict[str, Any]:
    menu = _load_menu(session, actor, menu_key)
    record = _find_record(menu, record_id)
    if "eliminar" not in _record_actions(session, actor, menu, record):
        raise _denied()
    return _answer(_write(
        session, actor, menu, action=DELETE, tab=_record_tab(menu, record), record_id=record_id, submitted={},
    ))


__all__ = [
    "MobileFormError", "delete_app_record", "get_app_form", "list_create_tabs", "list_record_actions",
    "save_app_record", "set_app_record_state",
]
