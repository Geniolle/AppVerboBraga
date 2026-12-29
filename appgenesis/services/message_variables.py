"""Variáveis de texto locais referenciadas explicitamente nos modelos de Mensagens."""
import re

from appgenesis.services.agenda_weekly_summary import SUMMARY_DEFAULTS
from appgenesis.services.profile import get_hidden_process_targets_from_rules


################################################################################
# (1) RESOLUÇÃO RESTRITA A CAMPOS ADICIONAIS DA SECÇÃO ATIVA
################################################################################

def variable_names(settings):
    return {
        name for key in (*SUMMARY_DEFAULTS, "intro_text")
        for name in re.findall(r"\{(custom_\w+)\}", settings.get(key) or "")
    }


def resolve_variables(session, entity_id, menus, settings, *, user_id=None):
    from appgenesis.services.message_form import message_fields

    names = variable_names(settings)
    fields = message_fields(menus, entity_id, settings, [],
                            session=session if user_id is not None else None, user_id=user_id)
    values = {f["source_key"]: f["value"] for f in fields if f["kind"] != "password"}
    definition = next((m for m in menus if m.get("key") == "sessoes"), {})
    rules = definition.get("process_subsequent_fields") or []
    hidden = get_hidden_process_targets_from_rules(rules, values)
    if "custom_mensagens" in hidden:
        return None
    result = {}
    for field in fields:
        key = field["source_key"]
        if key not in names:
            continue
        if (key.startswith(("custom_wa_", "custom_agenda_src_")) or key != field["key"]
                or field["kind"] not in {"text", "longtext"} or key in hidden
                or any(r.get("field_key") == key and r.get("trigger_field") not in values for r in rules)):
            return None
        value = (settings.get("additional_values") or {}).get(key)
        if not isinstance(value, str) or not value.strip():
            return None
        result[key] = value
    return result if result.keys() == names else None
