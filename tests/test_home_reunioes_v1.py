"""Home do líder: cartão "Reuniões (14 dias)" mostra só o tipo Reunião, nunca os Eventos."""

from datetime import date, timedelta

from appgenesis.services import agenda_weekly_summary as agenda
from appgenesis.services.leader_home import DEFAULT_TITLES, _events, normalize_leader_blocks_v1


def _record(tipo: str, title: str, days: int, state: str = "ativo") -> dict:
    today = date(2027, 1, 10)
    return {
        "state": state,
        "expired": False,
        "values": {
            agenda.AGENDA_MEETING_TYPE_FIELD: tipo,
            agenda.AGENDA_TITLE_FIELD: title,
            agenda.AGENDA_DATE_FIELD: (today + timedelta(days=days)).isoformat(),
            agenda.AGENDA_START_TIME_FIELD: "19:30",
            agenda.AGENDA_TARGET_DEPARTMENT_FIELD: "Pastoreio",
        },
    }


def test_bloco_reunioes_existe_e_entra_ligado_em_menus_antigos():
    assert DEFAULT_TITLES["reunioes"] == "Reuniões (14 dias)"
    blocks = {block["key"]: block for block in normalize_leader_blocks_v1({})}
    assert blocks["reunioes"]["enabled"] is True


def test_so_reunioes_saem_eventos_ficam_de_fora():
    today = date(2027, 1, 10)
    records = [
        _record("Reunião", "Planeamento pastoral", 2),
        _record("Evento", "Festa da igreja", 3),
        _record("Reunião", "Reunião antiga", -1),
        _record("Reunião", "Reunião cancelada", 4, state="inativo"),
    ]
    found = _events(records, today, meetings_only=True)
    assert [item["title"] for item in found] == ["Planeamento pastoral"]


def test_sem_filtro_continua_a_mostrar_todos_no_a_seguir():
    today = date(2027, 1, 10)
    records = [_record("Reunião", "Planeamento pastoral", 2), _record("Evento", "Festa da igreja", 3)]
    assert [item["title"] for item in _events(records, today)] == ["Planeamento pastoral", "Festa da igreja"]
