from pathlib import Path

from appgenesis.services.profile import resolve_field_list_options_v1

ROOT = Path(__file__).resolve().parents[1]


def test_opcoes_de_lista_manual_chegam_ao_valor_acionador():
    options = resolve_field_list_options_v1(
        current_menu_key="agenda",
        field_definition={
            "key": "custom_localizacao",
            "field_type": "list",
            "list_source_type": "manual",
            "manual_list_items": ["Sala A", "Sala B"],
        },
        sidebar_menu_settings=[],
    )
    assert [o["value"] for o in options] == ["Sala A", "Sala B"]


def test_handler_monta_mapa_de_opcoes_so_para_campos_lista():
    src = (ROOT / "appgenesis" / "routes" / "profile" / "page_handler.py").read_text(encoding="utf-8")
    assert "process_field_value_options_map" in src
    assert 'str(item.get("field_type") or "") in {"list", "flag"}' in src
    assert '[{"key": "1", "label": "Ativo"}]' in src


def test_template_tem_select_do_valor_acionador_e_mapa():
    html = (ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")
    assert "data-process-subsequent-trigger-value-select" in html
    assert "data-process-subsequent-trigger-options-map" in html


def test_js_troca_valor_acionador_conforme_campo():
    js = (ROOT / "static" / "js" / "modules" / "process_subsequent_fields_manager_v1.js").read_text(encoding="utf-8")
    assert "syncTriggerValueControl_v1(elements, \"\");" in js
    assert "readTriggerValueOptionsMap_v1(form)" in js
