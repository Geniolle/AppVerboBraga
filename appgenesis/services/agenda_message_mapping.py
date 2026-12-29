"""Campos do resumo provenientes do menu Agenda da entidade ativa."""
from appgenesis.services.agenda_weekly_summary import (
    AGENDA_DATE_FIELD, AGENDA_DETAILS_FIELD, AGENDA_LOCATION_FIELD, AGENDA_MEETING_TYPE_FIELD,
    AGENDA_START_TIME_FIELD, AGENDA_TARGET_DEPARTMENT_FIELD, AGENDA_TITLE_FIELD,
)


################################################################################
# (1) VALORES INICIAIS PARA A CONFIGURAÇÃO EXISTENTE
################################################################################

SOURCES = {
    "custom_agenda_src_type": (AGENDA_MEETING_TYPE_FIELD, {"list"}, "Origem do tipo de agendamento"),
    "custom_agenda_src_target": (AGENDA_TARGET_DEPARTMENT_FIELD, {"list"}, "Origem do departamento-alvo"),
    "custom_agenda_src_title": (AGENDA_TITLE_FIELD, {"text"}, "Origem do título"),
    "custom_agenda_src_date": (AGENDA_DATE_FIELD, {"date"}, "Origem da data"),
    "custom_agenda_src_time": (AGENDA_START_TIME_FIELD, {"time"}, "Origem da hora"),
    "custom_agenda_src_location": (AGENDA_LOCATION_FIELD, {"text", "list"}, "Origem do local"),
    "custom_agenda_src_details": (AGENDA_DETAILS_FIELD, {"longtext"}, "Origem dos assuntos"),
}


def mapping_enabled(menus, settings):
    if SOURCES.keys() & (settings.get("additional_values") or {}).keys():
        return True
    menu = next((m for m in menus if m.get("key") == "sessoes"), {})
    return any(f.get("key") in SOURCES for f in menu.get("process_additional_fields") or [])


def source_options(menus):
    agenda = next((m for m in menus if m.get("key") == "agenda"), {})
    rows = {r["field_key"]: r.get("header_key") for r in agenda.get("process_visible_field_rows") or []}
    fields = {f["key"]: f for f in agenda.get("process_additional_fields") or [] if f.get("key") in rows}
    pairs = {}
    for rule in agenda.get("process_subsequent_fields") or []:
        trigger, target = rule.get("trigger_field"), rule.get("field_key")
        source, destination = fields.get(trigger, {}), fields.get(target, {})
        value = rule.get("trigger_value")
        if (rule.get("effect", "show") == "show" and rule.get("operator", "equals") == "equals"
                and source.get("field_type") == destination.get("field_type") == "list"
                and destination.get("list_source_type") == "active_departments"
                and rows[trigger] == rows[target] and value and value in (source.get("manual_list_items") or [])):
            pairs.setdefault((trigger, target), set()).add(value)

    def compatible(key, field, original, kinds):
        if field.get("field_type") not in kinds:
            return False
        if original == AGENDA_MEETING_TYPE_FIELD:
            return any(key == trigger for trigger, _ in pairs)
        if original == AGENDA_TARGET_DEPARTMENT_FIELD:
            return any(key == target for _, target in pairs)
        return field.get("field_type") != "list" or field.get("list_source_type") == "manual"

    options = {
        selector: sorted(
            (dict(value=k, label=f["label"]) for k, f in fields.items() if compatible(k, f, original, kinds)),
            key=lambda item: item["label"].casefold(),
        )
        for selector, (original, kinds, _) in SOURCES.items()
    }
    return options, pairs


################################################################################
# (2) RESOLUÇÃO COMUM À PRÉ-VISUALIZAÇÃO, TESTE E RESUMO SEMANAL
################################################################################

def resolve_sources(menus, settings):
    options, pairs = source_options(menus)
    extra = settings.get("additional_values") or {}
    mapping = {original: extra.get(key, original) for key, (original, _, _) in SOURCES.items()}
    types = pairs.get((mapping[AGENDA_MEETING_TYPE_FIELD], mapping[AGENDA_TARGET_DEPARTMENT_FIELD]), set())
    choices = [dict(value=v, label=v) for v in sorted(types, key=str.casefold)]
    for key, (original, _, _) in SOURCES.items():
        if not any(o["value"] == mapping[original] for o in options[key]):
            return options, choices, None
    if settings.get("meeting_type") not in types:
        return options, choices, None
    return options, choices, mapping


def configured_summary(session, entity_id, settings, *, user_id=None):
    from appgenesis.menu_settings import get_sidebar_menu_settings

    menus = get_sidebar_menu_settings(session, active_entity_id=entity_id)
    from appgenesis.services.message_variables import variable_names, resolve_variables

    if variable_names(settings):
        variables = resolve_variables(session, entity_id, menus, settings, user_id=user_id)
        if variables is None:
            return None
        settings = {**settings, "summary_variables": variables}
    if not mapping_enabled(menus, settings):
        return settings
    _, _, mapping = resolve_sources(menus, settings)
    return {**settings, "agenda_sources": mapping} if mapping else None
