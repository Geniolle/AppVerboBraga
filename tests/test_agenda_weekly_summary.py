from datetime import date

from appgenesis.services.agenda_weekly_summary import (
    build_department_weekly_message,
    next_calendar_week,
    select_department_meetings,
    select_next_department_meetings,
)


def _record(record_id: str, *, meeting_date: str, target: str = "Pastoreio", title: str = "Reunião mensal pastoral", **values):
    return {
        "record_id": record_id,
        "state": "ativo",
        "expired": False,
        "values": {
            "custom_tipo_de_agendamento": "REUNIÃO",
            "custom_titulo_da_agenda": title,
            "custom_data_do_agendamento": meeting_date,
            "custom_hora_de_inicio": "20:30:00",
            "custom_localizacao": "Online",
            "custom_detalhes_do_agendamento": "Conversar sobre a próxima conferência",
            "custom_departamento_alvo": target,
            **values,
        },
    }


def test_selects_only_active_meetings_for_department_inside_week():
    records = [
        _record("2", meeting_date="2027-01-13"),
        _record("1", meeting_date="11/01/2027"),
        _record("3", meeting_date="2027-01-12", target="Diretoria"),
        _record("4", meeting_date="2027-01-12", custom_tipo_de_agendamento="EVENTO"),
        {**_record("5", meeting_date="2027-01-12"), "state": "inativo"},
    ]

    selected = select_department_meetings(
        records, department_name="PASTOREIO", start_date=date(2027, 1, 11), end_date=date(2027, 1, 17)
    )

    assert [meeting["record_id"] for meeting in selected] == ["1", "2"]


def test_test_selection_returns_next_three_without_week_window():
    records = [
        _record("3", meeting_date="2027-03-01"),
        _record("1", meeting_date="2027-01-11"),
        _record("2", meeting_date="2027-02-01"),
        _record("past", meeting_date="2026-12-01"),
        _record("other", meeting_date="2027-01-12", target="Diretoria"),
    ]

    selected = select_next_department_meetings(
        records, department_name="Pastoreio", today=date(2027, 1, 1), limit=3
    )

    assert [meeting["record_id"] for meeting in selected] == ["1", "2", "3"]


def test_builds_one_message_with_count_and_all_agenda_details():
    meetings = select_department_meetings(
        [_record("1", meeting_date="2027-01-11"), _record("2", meeting_date="2027-01-13", title="Reunião de oração")],
        department_name="Pastoreio",
        start_date=date(2027, 1, 11),
        end_date=date(2027, 1, 17),
    )

    message = build_department_weekly_message(
        meetings, department_name="Pastoreio", intro_text="Graça e paz! Não se esqueçam das próximas reuniões."
    )

    assert message.startswith("Graça e paz! Não se esqueçam das próximas reuniões.")
    assert "teremos 2 reuniões para Pastoreio" in message
    assert "Reunião mensal pastoral" in message
    assert "Assuntos: Conversar sobre a próxima conferência" in message
    assert "Data: 11/01/2027" in message
    assert "Horário: 20:30" in message
    assert "Local: Online" in message
    assert message.count("Data:") == 2


def test_next_meetings_test_text_does_not_claim_they_are_in_one_week():
    message = build_department_weekly_message(
        select_next_department_meetings(
            [_record("1", meeting_date="2027-01-11"), _record("2", meeting_date="2027-02-01")],
            department_name="Pastoreio",
            today=date(2027, 1, 1),
            limit=3,
        ),
        department_name="Pastoreio",
        intro_text="",
        weekly_window=False,
    )

    assert "As próximas 2 reuniões de Pastoreio são:" in message
    assert "Na próxima semana" not in message


def test_empty_week_has_no_message_and_missing_fields_get_safe_defaults():
    assert build_department_weekly_message([], department_name="Pastoreio", intro_text="Aviso") == ""
    meeting = select_department_meetings(
        [_record("1", meeting_date="2027-01-11", custom_hora_de_inicio="", custom_localizacao="")],
        department_name="Pastoreio",
        start_date=date(2027, 1, 11),
        end_date=date(2027, 1, 17),
    )[0]
    assert meeting["time"] == "Horário a definir"
    assert meeting["location"] == "Local a definir"


def test_next_calendar_week_is_monday_through_sunday_after_current_day():
    assert next_calendar_week(date(2027, 1, 10)) == (date(2027, 1, 11), date(2027, 1, 17))
    assert next_calendar_week(date(2027, 1, 11)) == (date(2027, 1, 18), date(2027, 1, 24))
