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


def test_guardar_campos_adicionais_preserva_layout_gravado():
    import json

    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    import appgenesis.services.process_settings.additional_field_service as svc

    cfg = {
        "additional_fields": [
            {"key": "custom_responsavel", "label": "Responsável", "field_type": "text", "auto_fill": "utilizador_logado"},
            {"key": "custom_resolucao_do_incidente", "label": "Resolução", "field_type": "text", "state_after": True},
            {"key": "custom_houve_algum_problema", "label": "Informar", "field_type": "flag", "keep_order": True},
        ]
    }
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("create table sidebar_menu_settings(menu_key text, menu_config text)"))
        conn.execute(text("insert into sidebar_menu_settings values (:k, :v)"), {"k": "app_reporte", "v": json.dumps(cfg)})

    saved_patch = {
        "_resolve_legacy_menu_alias": lambda k: k,
        "_menu_exists": lambda s, k: True,
        "ensure_sidebar_menu_settings_defaults": lambda s: None,
        "_load_menu_config": lambda s, k: json.loads(s.execute(text("select menu_config from sidebar_menu_settings")).scalar()),
    }
    originals = {name: getattr(svc, name) for name in saved_patch}
    original_protected = svc.SIDEBAR_MENU_ADDITIONAL_FIELDS_PROTECTED_KEYS
    try:
        for name, fn in saved_patch.items():
            setattr(svc, name, fn)
        svc.SIDEBAR_MENU_ADDITIONAL_FIELDS_PROTECTED_KEYS = set()
        session = sessionmaker(bind=engine)()
        posted = [
            {"key": "custom_responsavel", "label": "Responsável", "field_type": "text"},
            {"key": "custom_resolucao_do_incidente", "label": "Resolução", "field_type": "text"},
            {"key": "custom_houve_algum_problema", "label": "Informar", "field_type": "flag"},
        ]
        ok, _ = svc.update_sidebar_menu_additional_fields_v4(session, "app_reporte", posted)
        assert ok
        out = json.loads(session.execute(text("select menu_config from sidebar_menu_settings")).scalar())
        by_key = {f["key"]: f for f in out["additional_fields"]}
        assert by_key["custom_responsavel"]["auto_fill"] == "utilizador_logado"
        assert by_key["custom_resolucao_do_incidente"]["state_after"] is True
        assert by_key["custom_houve_algum_problema"]["keep_order"] is True
    finally:
        for name, fn in originals.items():
            setattr(svc, name, fn)
        svc.SIDEBAR_MENU_ADDITIONAL_FIELDS_PROTECTED_KEYS = original_protected
