"""Campos administráveis do resumo de reuniões por entidade."""
from datetime import datetime
from zoneinfo import ZoneInfo

from appgenesis.services.agenda_weekly_summary import (
    build_department_weekly_message, select_next_department_meetings,
)
from appgenesis.services.process_records_service import list_process_records
from appgenesis.services.agenda_message_mapping import SOURCES, configured_summary, mapping_enabled, resolve_sources
from appgenesis.services.message_purposes import text_binding, text_purposes

################################################################################
# (1) METADADOS DO FORMULÁRIO
################################################################################

def message_fields(menu_settings, entity_id, settings, departments, *, session=None, user_id=None):
    from appgenesis.services.message_transport import TRANSPORT_FIELD, transport_key
    from appgenesis.services.message_transport import SESSION_FIELD, ACTIONS
    from appgenesis.services.process_tabs import resolve_subprocess_section_fields_v1

    fields = resolve_subprocess_section_fields_v1(
        "sessoes", "custom_mensagens", menu_settings, active_entity_id=entity_id
    )
    definition = next((row for row in menu_settings if row.get("key") == "sessoes"), {})
    metadata = {f["key"]: f for f in definition.get("process_additional_fields", [])}
    levels = None
    if session is not None:
        from appgenesis.services.access_filter import hidden_tab_keys_v1, object_field_levels_v1
        scope = dict(entity_id=entity_id, user_id=user_id, menu_key="sessoes")
        if "custom_mensagens" in hidden_tab_keys_v1(session, **scope):
            return []
        levels = object_field_levels_v1(session, **scope)
    choices = text_purposes("sessoes", metadata.values(), {
        row["field_key"]: row.get("header_key") for row in definition.get("process_visible_field_rows", [])
        if row.get("field_key")
    })
    mapped = mapping_enabled(menu_settings, settings)
    if mapped:
        source_lists, meeting_types, _ = resolve_sources(menu_settings, settings)
    result = []
    for field in fields:
        raw = field["key"]
        if raw not in metadata or not raw.startswith("custom_") or (levels is not None and raw not in levels):
            continue
        source = metadata[raw]
        key = field["key"].removeprefix("custom_wa_")
        kind = source.get("field_type", "text")
        # Os campos novos conservam a chave completa. Só os antigos usam o nome da integração.
        if settings and key != "access_token" and (
            key not in settings or key in {"token_configured", "additional_values"}
        ):
            key = raw
        binding = text_binding(source)
        if binding and source.get("message_purpose"):
            if binding == "additional":
                key = raw
            elif binding in choices and (levels is None or binding in levels):
                key = binding.removeprefix("custom_wa_")
            else:
                continue
        if key == "access_token":
            kind = "password"
        elif kind not in {"text", "longtext", "phone", "number", "date", "email", "time", "flag", "list"}:
            continue
        value = settings.get(key, settings.get("additional_values", {}).get(raw, ""))
        if kind == "password":
            value = ""
        options = field.get("options") or []
        if source.get("list_source_type") == "active_departments":
            options = departments
        elif kind == "list" and not options:
            options = [dict(value=v, label=v) for v in source.get("manual_list_items") or []]
        if mapped and raw in SOURCES:
            kind = "list"
            options = source_lists[raw]
            value = value or SOURCES[raw][0]
        if mapped and key == "meeting_type":
            options = meeting_types
        if mapped and (raw in SOURCES or key == "meeting_type") and not any(
            o["value"] == value for o in options
        ):
            value = ""
        controls = {}
        if raw in (TRANSPORT_FIELD, SESSION_FIELD):
            if kind != "list":
                continue
            labels = {}
            for entry in source.get("manual_list_items") or []:
                code, _, label = entry.partition("|")
                if code.strip() and label.strip():
                    labels[code.strip()] = label.strip()
            if raw == TRANSPORT_FIELD:
                value = transport_key(settings.get("additional_values", {}))
                options = [dict(value=k, label=v) for k, v in labels.items()]
                if value not in labels:
                    value = ""
            else:
                controls = labels
                kind = "actions"
        if key == "weekday":
            options = [dict(value=i, label=opt["label"]) for i, opt in enumerate(options)]
        group = metadata.get(source.get("field_group")) or {}
        if group.get("field_type") != "group":
            group = {}
        result.append(dict(
            controls=controls, actions=[key for key in controls if key in ACTIONS],
            field_group=group.get("key", ""), field_group_label=group.get("label", ""),
            occupation=source.get("occupation", "normal"), row_size=source.get("row_size") or "",
            purpose_source=binding if binding in choices else "",
            key=key, source_key=raw, kind=kind, label=field["label"], value=value, options=options,
            required=bool(source.get("is_required") or field.get("required")),
            readonly=bool(field.get("object_readonly") or (levels is not None and (
                not levels[raw] or (binding in choices and not levels.get(binding))
            ))),
            maxlength=field.get("size") if kind in {"text", "longtext", "email", "phone"} else None,
        ))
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
    settings = configured_summary(session, entity_id, settings)
    if not settings:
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
