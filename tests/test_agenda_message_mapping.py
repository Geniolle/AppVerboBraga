from datetime import date

from appgenesis.services.agenda_message_mapping import SOURCES, resolve_sources
from appgenesis.services.agenda_summary_fields import add_fields
from appgenesis.services.agenda_weekly_summary import select_department_meetings, select_next_department_meetings
from appgenesis.services.message_form import message_fields


################################################################################
# (1) FONTES DA ENTIDADE, TESTE E SEMANA
################################################################################

def _agenda():
    fields = [
        dict(key="custom_categoria", field_type="list", label="Tipo", list_source_type="manual",
             manual_list_items=["Encontro", "Evento"]),
        dict(key="custom_equipa", field_type="list", label="Alvo", list_source_type="active_departments"),
        dict(key="custom_nome", field_type="text", label="Nome"),
        dict(key="custom_dia", field_type="date", label="Data"),
        dict(key="custom_hora", field_type="time", label="Hora"),
        dict(key="custom_sala", field_type="text", label="Local"),
        dict(key="custom_pauta", field_type="longtext", label="Pauta"),
    ]
    mapping = dict(zip(SOURCES, (f["key"] for f in fields), strict=True))
    menu = dict(key="agenda", process_additional_fields=fields,
                process_visible_field_rows=[dict(field_key=f["key"], header_key="custom_aba") for f in fields],
                process_subsequent_fields=[dict(trigger_field="custom_categoria", field_key="custom_equipa",
                                                trigger_value="Encontro", effect="show", operator="equals")])
    return menu, dict(meeting_type="Encontro", additional_values=mapping)


def test_same_sources_for_preview_and_weekly():
    menu, settings = _agenda()
    _, choices, mapping = resolve_sources([menu], settings)
    assert choices == [{"label": "Encontro", "value": "Encontro"}]
    day = date(2027, 1, 3)
    records = [dict(state="ativo", values=dict(
        custom_categoria=kind, custom_equipa=team, custom_nome="Planeamento", custom_dia=day,
        custom_hora="13:00", custom_sala="Online", custom_pauta="Visitas", custom_titulo_da_agenda="Ignorar",
    )) for kind, team in [("Evento", "A"), ("Encontro", "B"), ("Encontro", "A")]]
    args = dict(department_name="A", config={**settings, "agenda_sources": mapping})
    preview = select_next_department_meetings(records, today=day, **args)
    assert preview == select_department_meetings(records, start_date=day, end_date=day, **args)
    assert len(preview) == 1
    assert [preview[0][k] for k in ("title", "details", "time", "location")] == [
        "Planeamento", "Visitas", "13:00", "Online"]


def test_invalid_or_invisible_source_blocks_resolution():
    menu, settings = _agenda()
    assert resolve_sources([], settings)[2] is None
    assert resolve_sources([menu], dict(settings, meeting_type="Evento"))[2] is None
    assert resolve_sources([menu], dict(settings, additional_values={
        **settings["additional_values"], "custom_agenda_src_date": "custom_hora"}))[2] is None
    menu["process_visible_field_rows"].pop()
    assert resolve_sources([menu], settings)[2] is None
    menu, settings = _agenda()
    menu["process_subsequent_fields"][0]["effect"] = "readonly"
    assert resolve_sources([menu], settings)[2] is None


def test_selectors_are_local_idempotent_and_populated_from_agenda():
    agenda, settings = _agenda()
    config = dict(local_process_fields=True, additional_fields=[
        dict(key="custom_mensagens", label="Mensagens", field_type="header"),
        dict(key="custom_wa_intro_text", label="Início", field_type="longtext"),
        dict(key="custom_wa_meeting_type", label="Tipo", field_type="list", manual_list_items=["Outro"]),
    ], process_visible_field_rows=[dict(field_key=k, header_key="custom_mensagens")
                                   for k in ("custom_wa_intro_text", "custom_wa_meeting_type")])
    assert add_fields(config, agenda_sources=True) == 7
    assert add_fields(config, agenda_sources=True) == 0
    menu = dict(key="sessoes", process_additional_fields=config["additional_fields"],
                process_visible_field_rows=config["process_visible_field_rows"])
    fields = {f["key"]: f for f in message_fields([agenda, menu], 1, settings, [])}
    assert fields["meeting_type"]["options"] == [{"label": "Encontro", "value": "Encontro"}]
    for key in SOURCES:
        assert fields[key]["value"] == settings["additional_values"][key]
        assert fields[key]["required"] and fields[key]["kind"] == "list"


def test_activation_is_scoped_and_invalid_mapping_cannot_fall_back(monkeypatch):
    from appgenesis.services.agenda_message_mapping import configured_summary

    agenda, settings = _agenda()
    local = dict(key="sessoes", process_additional_fields=[dict(key=k) for k in SOURCES])
    menus = {1: [agenda, local], 2: [agenda], 3: []}
    monkeypatch.setattr("appgenesis.menu_settings.get_sidebar_menu_settings",
                        lambda session, active_entity_id: menus[active_entity_id])
    assert configured_summary(None, 1, settings)["agenda_sources"]
    legacy = dict(meeting_type="Reunião", additional_values={})
    assert configured_summary(None, 2, legacy) == legacy
    assert configured_summary(None, 1, legacy) is None
    assert configured_summary(None, 3, settings) is None
