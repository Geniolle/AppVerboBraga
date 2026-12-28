"""Finalidades dos textos configuráveis da aba Mensagens."""
from appgenesis.services.agenda_weekly_summary import SUMMARY_DEFAULTS


################################################################################
# (1) VÍNCULOS ENTRE CAMPOS DO MENU E TEXTOS DA INTEGRAÇÃO
################################################################################

_TEXT_KEYS = {"custom_wa_" + key for key in (*SUMMARY_DEFAULTS, "intro_text")}


def text_purposes(menu_key, fields, headers):
    if menu_key != "sessoes":
        return {}
    return {
        item["key"]: item["label"]
        for item in fields
        if item.get("key") in _TEXT_KEYS and item.get("field_type") == "longtext"
        and headers.get(item["key"]) == "custom_mensagens"
    }


def text_binding(item):
    key = item["key"]
    if item.get("field_type") != "longtext" or (
        key.startswith("custom_wa_") and key not in _TEXT_KEYS
    ):
        return ""
    return item.get("message_purpose") or (key if key in _TEXT_KEYS else "additional")


def assign_text_purpose(menu_key, fields, headers, target, purpose):
    choices = text_purposes(menu_key, fields, headers)
    if (not choices or not text_binding(target) or headers.get(target["key"]) != "custom_mensagens"
            or (purpose != "additional" and purpose not in choices)):
        return "Finalidade inválida para este campo."
    if purpose != "additional" and any(
        item["key"] != target["key"] and headers.get(item["key"]) == "custom_mensagens"
        and text_binding(item) == purpose for item in fields
    ):
        return "Esta finalidade já está atribuída. Desvincule primeiro o outro campo."
    target["message_purpose"] = purpose
    return ""
