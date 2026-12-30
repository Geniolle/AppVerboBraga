"""Persist only fields assigned to the active entity's Messages section."""
from datetime import date, time
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException

from appgenesis.services.profile import (
    get_hidden_process_targets_from_rules,
    get_readonly_process_targets_from_rules,
)
from appgenesis.services.agenda_weekly_summary import SUMMARY_DEFAULTS
from appgenesis.services.whatsapp_settings import (
    lock_message_settings, public_whatsapp_settings, save_whatsapp_settings,
)


################################################################################
# (1) VALIDAR OS VALORES SUBMETIDOS CONTRA O FORMULÁRIO DO SERVIDOR
################################################################################

def _parse(field, raw):
    kind = field["kind"]
    if not isinstance(raw, str):
        raise HTTPException(422, "Formato de campo inválido.")
    value = raw.strip()
    if not value:
        if field["key"] in {"weekday", "preview_limit"}:
            raise HTTPException(422, f"Preencha {field['label']}.")
        return False if kind == "flag" else ""
    try:
        if kind == "flag":
            if value not in {"true", "false"}:
                raise ValueError
            return value == "true"
        if kind == "list" and value not in {str(o["value"]) for o in field["options"]}:
            raise ValueError
        if kind == "number" and not Decimal(value).is_finite():
            raise ValueError
        if kind == "date":
            date.fromisoformat(value)
        if kind == "time":
            time.fromisoformat(value)
        if field.get("maxlength") and len(value) > field["maxlength"]:
            raise ValueError
        if field["key"] in {"weekday", "preview_limit"}:
            return int(value)
    except (ValueError, InvalidOperation):
        raise HTTPException(422, f"Valor inválido em {field['label']}.") from None
    return value


def validated_changes(fields, form, rules, has_token):
    by_key = {f["key"]: f for f in fields}
    allowed = {k for k, field in by_key.items() if field["kind"] != "actions"}
    if "access_token" in allowed:
        allowed.add("clear_access_token")
    # Metadados do controlador de navegação. Nunca gravar nem usar como destino.
    submitted = set(form) - {"return_url", "appgenesis_after_save"}
    if not fields or len(fields) != len(by_key) or submitted - allowed or (form and not submitted):
        raise HTTPException(422, "Verifique os campos configurados em Mensagens.")
    if any(len(form.getlist(k)) != 1 or not isinstance(form[k], str) for k in form):
        raise HTTPException(422, "Campo repetido em Mensagens.")
    saved = {f["source_key"]: f["value"] for f in fields}
    current = dict(saved)
    for k, f in by_key.items():
        if f.get("readonly"):
            continue
        if k in form and f["kind"] != "password":
            current[f["source_key"]] = form[k]
        elif f["kind"] == "flag":
            current[f["source_key"]] = False
    # Um valor adulterado de um campo bloqueado não pode desbloquear outro.
    blocked = set()
    for _ in range(len(fields) + 2):
        hidden = get_hidden_process_targets_from_rules(rules, current)
        locked = get_readonly_process_targets_from_rules(rules, saved, current)
        # A associação a outro campo não permite contornar o bloqueio do original.
        restricted = hidden | locked | blocked
        linked = {f["source_key"] for f in fields if f.get("purpose_source") in restricted}
        new = (hidden | locked | linked) - blocked
        if not new:
            break
        blocked.update(new)
        for key in new & saved.keys():
            current[key] = saved[key]
    if "custom_mensagens" in blocked:
        raise HTTPException(403, "Secção indisponível.")
    changes = {}
    for key, f in by_key.items():
        if f["source_key"] in blocked or f.get("readonly"):
            continue
        if key in form or f["kind"] == "flag":
            changes[key] = _parse(f, form.get(key, "false"))
        value = changes.get(key, f["value"])
        if key == "access_token":
            clear = form.get("clear_access_token") == "true"
            if clear and value:
                raise HTTPException(422, "Escolha entre remover ou substituir a credencial.")
            changes["clear_access_token"] = clear
            value = value or (has_token and not clear)
        if f.get("required") and (value in ("", None) or value is False):
            raise HTTPException(422, f"Preencha {f['label']}.")
    return changes


################################################################################
# (2) ATUALIZAR A FICHA SEM SUBSTITUIR CAMPOS AUSENTES OU DESATIVADOS
################################################################################

def save_form(session, entity_id, user_id, form):
    from appgenesis.menu_settings import get_sidebar_menu_settings
    from appgenesis.services.message_form import message_fields
    from appgenesis.services.page import _active_department_options_v1

    lock_message_settings(session, entity_id)
    settings = public_whatsapp_settings(session, entity_id)
    menus = get_sidebar_menu_settings(session, active_entity_id=entity_id)
    fields = message_fields(menus, entity_id, settings, _active_department_options_v1(session, entity_id),
                            session=session, user_id=user_id)
    definition = next((row for row in menus if row.get("key") == "sessoes"), {})
    changes = validated_changes(fields, form, definition.get("process_subsequent_fields", []),
                                settings["token_configured"])
    from appgenesis.services.agenda_message_mapping import SOURCES, mapping_enabled, resolve_sources

    if mapping_enabled(menus, settings) and changes.keys() & (SOURCES.keys() | {"meeting_type"}):
        proposed = {
            "additional_values": {**settings["additional_values"], **{k: changes[k] for k in SOURCES if k in changes}},
            "meeting_type": changes.get("meeting_type", settings["meeting_type"]),
        }
        if not resolve_sources(menus, proposed)[2]:
            raise HTTPException(422, "Verifique o tipo, o departamento-alvo e as origens da Agenda.")
    persist_changes(session, entity_id, settings, changes)


def persist_changes(session, entity_id, settings, changes):
    values = {**settings, **changes}
    values.pop("token_configured")
    extras = dict(values.pop("additional_values"))
    for key in changes:
        if key.startswith("custom_"):
            extras[key] = values.pop(key)
    texts = {key: values.pop(key) for key in SUMMARY_DEFAULTS}
    values.setdefault("access_token", "")
    values.setdefault("clear_access_token", False)
    save_whatsapp_settings(session, entity_id=entity_id, summary_texts=texts,
                           additional_values=extras, **values)
