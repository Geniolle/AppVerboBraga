"""Campos administráveis do resumo de reuniões por entidade."""
from datetime import datetime
from zoneinfo import ZoneInfo

from appgenesis.services.agenda_weekly_summary import (
    build_department_weekly_message, select_next_department_meetings,
)
from appgenesis.services.process_records_service import list_process_records

################################################################################
# (1) METADADOS DO FORMULÁRIO
################################################################################

def message_fields(menu_settings, entity_id, settings, departments):
    from appgenesis.services.process_tabs import resolve_subprocess_section_fields_v1

    fields = resolve_subprocess_section_fields_v1(
        "sessoes", "custom_mensagens", menu_settings, active_entity_id=entity_id
    )
    definition = next((row for row in menu_settings if row.get("key") == "sessoes"), {})
    metadata = {f["key"]: f for f in definition.get("process_additional_fields", [])}
    result = []
    for field in fields:
        source = metadata.get(field["key"], field)
        key = field["key"].removeprefix("custom_wa_")
        kind = source.get("field_type", "text")
        if key == "access_token":
            kind = "password"
        value = settings.get(key, "")
        options = field.get("options") or []
        if source.get("list_source_type") == "active_departments":
            options = departments
        elif kind == "list" and not options:
            options = [dict(value=v, label=v) for v in source.get("manual_list_items") or []]
        if key == "weekday":
            options = [dict(value=i, label=opt["label"]) for i, opt in enumerate(options)]
        result.append(dict(key=key, kind=kind, label=field["label"], value=value, options=options))
    return result


################################################################################
# (2) PRÉ-VISUALIZAÇÃO E TESTE COM A MESMA SELEÇÃO
################################################################################

def preview_message(session, entity_id, settings):
    from appgenesis.services.page import _active_department_options_v1

    department = settings["department_name"]
    if not department or not any(
        item["value"] == department for item in _active_department_options_v1(session, entity_id)
    ):
        return ""
    now = datetime.now(ZoneInfo(settings["timezone"]))
    meetings = select_next_department_meetings(
        list_process_records(session, entity_id=entity_id, menu_key="agenda", state="ativo"),
        department_name=department, config=settings, today=now.date(), current_time=now.time(),
        limit=settings["preview_limit"],
    )
    return build_department_weekly_message(
        meetings, department_name=department, config=settings, intro_text=settings["intro_text"], weekly_window=False,
    )
