from datetime import date

from appgenesis.services.agenda_weekly_summary import (
    SUMMARY_DEFAULTS, build_department_weekly_message, select_department_meetings,
    select_next_department_meetings,
)
from appgenesis.services.agenda_summary_fields import LABELS, add_fields


################################################################################
# (1) A MESMA CONFIGURAÇÃO NO TESTE E NO ENVIO SEMANAL
################################################################################

def test_custom_type_and_templates_in_both_flows():
    day = date(2027, 1, 11)
    config = dict(meeting_type="Sessão pastoral", preview_one="Teste {departamento}",
                  weekly_one="Total {quantidade}", missing_location="A confirmar",
                  item_text="{titulo}\nPauta {assuntos}\n{data} {hora} {local}")
    records = [{"state": "ativo", "values": {
        "custom_tipo_de_agendamento": kind, "custom_departamento_alvo": "Equipa",
        "custom_titulo_da_agenda": "Plano {hora}", "custom_hora_de_inicio": "09:15",
        "custom_data_do_agendamento": day,
    }} for kind in ("Reunião", "Sessão pastoral", "Evento")]
    kwargs = dict(department_name="Equipa", config=config)
    preview = select_next_department_meetings(records, today=day, **kwargs)
    weekly = select_department_meetings(records, start_date=day, end_date=day, **kwargs)
    assert preview == weekly and len(weekly) == 1
    for scheduled, heading in [(True, "Total 1"), (False, "Teste Equipa")]:
        result = build_department_weekly_message(weekly, intro_text="", weekly_window=scheduled, **kwargs)
        assert result == heading + "\n\nPlano {hora}\n11/01/2027 09:15 A confirmar"


def test_add_fields_preserves_existing_customization_and_is_idempotent():
    config = dict(local_process_fields=True,
                  additional_fields=[{"key": "custom_mensagens"}, {"key": "custom_wa_intro_text"}],
                  process_visible_field_rows=[{"field_key": "custom_wa_intro_text", "header_key": "custom_mensagens"}])
    assert LABELS.keys() == SUMMARY_DEFAULTS.keys()
    assert add_fields(config) == len(LABELS)
    config["additional_fields"][-1]["label"] = "Personalizado"
    assert add_fields(config) == 0
    assert config["additional_fields"][-1]["label"] == "Personalizado"
    assert all(r["header_key"] == "custom_mensagens" for r in config["process_visible_field_rows"])
