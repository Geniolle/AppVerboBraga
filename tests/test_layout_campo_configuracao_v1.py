from pathlib import Path

from appgenesis.services.process_settings.additional_field_service import (
    normalize_menu_process_additional_fields,
)

ROOT = Path(__file__).resolve().parents[1]


def test_normalizador_mantem_full_width_e_line_alone():
    raw = [
        {"key": "custom_comentario", "label": "Resumo da aula", "field_type": "text", "full_width": True, "line_alone": True},
        {"key": "custom_sala", "label": "Sala", "field_type": "list", "full_width": False},
    ]
    out = {f["key"]: f for f in normalize_menu_process_additional_fields(raw)}
    assert out["custom_comentario"]["full_width"] is True
    assert out["custom_comentario"]["line_alone"] is True
    assert "full_width" not in out["custom_sala"]


def test_formulario_de_layout_existe_na_aba_configuracao_dos_campos():
    html = (ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")
    assert 'action="/settings/menu/process-field-layout"' in html
    assert 'name="line_alone"' in html
    assert 'name="full_width"' in html


def test_rota_de_layout_registrada():
    src = (ROOT / "appgenesis" / "routes" / "profile" / "process_settings" / "field_handlers.py").read_text(encoding="utf-8")
    assert '"/settings/menu/process-field-layout"' in src


def test_js_renderiza_linha_sozinha_com_quebra():
    js = (ROOT / "static" / "js" / "new_user" / "06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert "field.lineAlone" in js
    assert "process-line-break-v1" in js
