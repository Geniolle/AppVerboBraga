from appgenesis.routes.profile.process_settings import additional_field_handlers
from appgenesis.services.process_settings.additional_field_service import (
    _rebuild_menu_process_hierarchy_from_additional_fields_v1,
    normalize_menu_process_additional_fields,
)


def test_campos_com_mesmo_nome_sao_permitidos_em_cabecalhos_diferentes():
    normalized = normalize_menu_process_additional_fields(
        [
            {"key": "custom_sala", "label": "Reporte sala", "field_type": "header"},
            {"key": "custom_ocorrencia", "label": "Reporte ocorrência", "field_type": "header"},
            {"key": "custom_data_sala", "label": "Data", "field_type": "date", "header_key": "custom_sala"},
            {"key": "custom_data_ocorrencia", "label": "Data", "field_type": "date", "header_key": "custom_ocorrencia"},
        ]
    )

    data_fields = [field for field in normalized if field["label"] == "Data"]
    assert len(data_fields) == 2
    assert {field["key"] for field in data_fields} == {
        "custom_data_sala",
        "custom_data_ocorrencia",
    }
    assert {field["header_key"] for field in data_fields} == {
        "custom_sala",
        "custom_ocorrencia",
    }


def test_campo_repetido_no_mesmo_cabecalho_continua_a_ser_rejeitado():
    normalized = normalize_menu_process_additional_fields(
        [
            {"key": "custom_sala", "label": "Reporte sala", "field_type": "header"},
            {"key": "custom_data_1", "label": "Data", "field_type": "date", "header_key": "custom_sala"},
            {"key": "custom_data_2", "label": "Data", "field_type": "date", "header_key": "custom_sala"},
        ]
    )

    assert [field["key"] for field in normalized if field["label"] == "Data"] == [
        "custom_data_1"
    ]


def test_mesmo_cabecalho_rejeita_duplicado_automatico_e_explicito():
    normalized = normalize_menu_process_additional_fields(
        [
            {"key": "custom_sala", "label": "Reporte sala", "field_type": "header"},
            {"key": "custom_data_1", "label": "Data", "field_type": "date"},
            {
                "key": "custom_data_2",
                "label": "Data",
                "field_type": "date",
                "header_key": "custom_sala",
            },
        ]
    )

    assert [field["key"] for field in normalized if field["label"] == "Data"] == [
        "custom_data_1"
    ]


def test_reconstrucao_respeita_cabecalho_escolhido_no_campo():
    fields = normalize_menu_process_additional_fields(
        [
            {"key": "custom_sala", "label": "Reporte sala", "field_type": "header"},
            {"key": "custom_ocorrencia", "label": "Reporte ocorrência", "field_type": "header"},
            {"key": "custom_data_ocorrencia", "label": "Data", "field_type": "date", "header_key": "custom_ocorrencia"},
            {"key": "custom_data_sala", "label": "Data", "field_type": "date", "header_key": "custom_sala"},
        ]
    )

    config = _rebuild_menu_process_hierarchy_from_additional_fields_v1({}, fields)
    rows_by_field = {row["field_key"]: row for row in config["process_visible_field_rows"]}

    assert rows_by_field["custom_data_ocorrencia"]["header_key"] == "custom_ocorrencia"
    assert rows_by_field["custom_data_sala"]["header_key"] == "custom_sala"


def test_guardar_campos_adicionais_preserva_nova_atribuicao_de_cabecalho(monkeypatch):
    old_config = {
        "additional_fields": [
            {"key": "custom_sala", "label": "Reporte sala", "field_type": "header"},
            {"key": "custom_ocorrencia", "label": "Reporte ocorrência", "field_type": "header"},
            {"key": "custom_data_sala", "label": "Data", "field_type": "date", "header_key": "custom_sala"},
            {"key": "custom_data_ocorrencia", "label": "Data", "field_type": "date", "header_key": "custom_ocorrencia"},
        ],
        "process_visible_fields": ["custom_data_sala"],
        "process_visible_field_rows": [
            {"field_key": "custom_data_sala", "header_key": "custom_sala"}
        ],
        "process_visible_field_header_map": {"custom_data_sala": "custom_sala"},
    }
    current_config = {
        "additional_fields": old_config["additional_fields"],
        "process_visible_fields": ["custom_data_sala", "custom_data_ocorrencia"],
        "process_visible_field_rows": [
            {"field_key": "custom_data_sala", "header_key": "custom_sala"},
            {"field_key": "custom_data_ocorrencia", "header_key": "custom_ocorrencia"},
        ],
        "process_visible_field_header_map": {
            "custom_data_sala": "custom_sala",
            "custom_data_ocorrencia": "custom_ocorrencia",
        },
    }
    written = {}
    monkeypatch.setattr(
        additional_field_handlers,
        "_read_sidebar_menu_config_v1",
        lambda _session, _menu_key: current_config,
    )
    monkeypatch.setattr(
        additional_field_handlers,
        "_write_sidebar_menu_config_v1",
        lambda _session, _menu_key, config: written.update(config),
    )

    class Session:
        def commit(self):
            pass

    additional_field_handlers._restore_menu_header_assignments_after_additional_fields_v1(
        Session(), "app_reporte", old_config
    )

    assert written["process_visible_field_header_map"] == {
        "custom_data_sala": "custom_sala",
        "custom_data_ocorrencia": "custom_ocorrencia",
    }
