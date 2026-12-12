from __future__ import annotations

from datetime import date

from appgenesis.services.dados_organizativos import date_allowed_by_entity_calendar_v1
from appgenesis.services.process_settings.additional_field_service import normalize_menu_process_additional_fields


def test_sem_dias_configurados_nao_limita():
    assert date_allowed_by_entity_calendar_v1([], date(2026, 12, 11)) is True


def test_so_dias_de_trabalho_passam():
    dias = ["Segunda", "Quinta"]
    # 2026-12-14 e segunda-feira; 2026-12-15 e terca-feira.
    assert date_allowed_by_entity_calendar_v1(dias, date(2026, 12, 14)) is True
    assert date_allowed_by_entity_calendar_v1(dias, date(2026, 12, 17)) is True
    assert date_allowed_by_entity_calendar_v1(dias, date(2026, 12, 15)) is False


def test_texto_iso_e_aceito_e_data_invalida_nao_passa():
    assert date_allowed_by_entity_calendar_v1(["Segunda"], "2026-12-14") is True
    assert date_allowed_by_entity_calendar_v1(["Segunda"], "nao-e-data") is False
    assert date_allowed_by_entity_calendar_v1(["Segunda"], None) is False


def test_flag_calendario_so_persiste_em_campo_data():
    out = normalize_menu_process_additional_fields(
        [
            {"key": "custom_data_x", "label": "Data X", "field_type": "date", "use_entity_calendar": True},
            {"key": "custom_texto_x", "label": "Texto X", "field_type": "text", "use_entity_calendar": True},
        ]
    )
    por_chave = {item["key"]: item for item in out}
    assert por_chave["custom_data_x"]["use_entity_calendar"] is True
    assert "use_entity_calendar" not in por_chave["custom_texto_x"]
