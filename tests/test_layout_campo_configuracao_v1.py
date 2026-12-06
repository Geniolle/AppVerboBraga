from pathlib import Path

from appgenesis.services.process_settings.additional_field_service import (
    normalize_menu_process_additional_fields,
)

ROOT = Path(__file__).resolve().parents[1]


def test_normalizador_converte_dados_antigos_em_ocupacao():
    raw = [
        {"key": "custom_comentario", "label": "Resumo da aula", "field_type": "text", "line_alone": True},
        {"key": "custom_titulo", "label": "Titulo", "field_type": "text", "full_width": True},
        {"key": "custom_sala", "label": "Sala", "field_type": "list"},
        {"key": "custom_novo", "label": "Novo", "field_type": "text", "occupation": "full", "line_alone": True},
    ]
    out = {f["key"]: f for f in normalize_menu_process_additional_fields(raw)}
    assert out["custom_comentario"]["occupation"] == "alone"
    assert out["custom_titulo"]["occupation"] == "full"
    assert "occupation" not in out["custom_sala"]
    assert out["custom_novo"]["occupation"] == "full"
    assert "line_alone" not in out["custom_comentario"]
    assert "full_width" not in out["custom_titulo"]


def test_normalizador_aceita_negativos_so_em_numero_e_bloqueio_so_com_auto_fill():
    raw = [
        {"key": "custom_qtd", "label": "Quantidade", "field_type": "number", "allow_negative": True},
        {"key": "custom_txt", "label": "Texto", "field_type": "text", "allow_negative": True},
        {"key": "custom_resp", "label": "Responsavel", "field_type": "nome", "auto_fill": "utilizador_logado", "auto_fill_editable": True},
        {"key": "custom_outro", "label": "Outro", "field_type": "text", "auto_fill_editable": True},
    ]
    out = {f["key"]: f for f in normalize_menu_process_additional_fields(raw)}
    assert out["custom_qtd"]["allow_negative"] is True
    assert "allow_negative" not in out["custom_txt"]
    assert out["custom_resp"]["auto_fill_editable"] is True
    assert "auto_fill_editable" not in out["custom_outro"]


def test_layout_do_campo_fica_dentro_do_editor_de_campos_configurados():
    html = (ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")
    editor_start = html.index("data-process-fields-config-editor-block")
    editor_end = html.index("data-process-fields-config-submit", editor_start)
    editor = html[editor_start:editor_end]
    assert "data-process-field-layout-editor" in editor
    assert 'name="layout_field_key"' in editor
    assert 'name="layout_occupation"' in editor
    assert 'name="layout_allow_negative"' in editor
    assert 'name="layout_auto_fill_editable"' in editor
    assert "settings-process-field-layout-card" not in html
    assert "/settings/menu/process-field-layout" not in html


def test_rota_process_fields_aceita_layout_e_rota_separada_removida():
    src = (ROOT / "appgenesis" / "routes" / "profile" / "process_settings" / "field_handlers.py").read_text(encoding="utf-8")
    assert "layout_field_key" in src
    assert "layout_occupation" in src
    assert "update_sidebar_menu_additional_field_layout_v1" in src
    assert '"/settings/menu/process-field-layout"' not in src


def test_js_gravar_campo_preserva_layout_apos_limpar_editor():
    # addOrUpdate chama clearEditor (zera layout_field_key); o layout tem de ser capturado antes e reposto antes do envio.
    js = (ROOT / "static" / "js" / "modules" / "process_fields_config_manager_v7.js").read_text(encoding="utf-8")
    captura = js.index("const layoutCapturado = capturarLayoutV7(elements);")
    add = js.index("manager.addOrUpdate(item);", captura)
    repoe = js.index("restaurarLayoutV7(elements, layoutCapturado);", add)
    envio = js.index("enviarSalvarAjaxV7(form, manager, editorCardEl);", repoe)
    assert captura < add < repoe < envio


def test_js_mostra_controles_por_tipo_e_opcoes_de_auto_fill():
    js = (ROOT / "static" / "js" / "modules" / "process_fields_config_manager_v7.js").read_text(encoding="utf-8")
    assert "AUTO_FILL_OPCOES_POR_TIPO_V1" in js
    assert "mostrarPorTipo_v7" in js


def test_js_sincroniza_layout_no_editor_e_ignora_cabecalhos():
    js = (ROOT / "static" / "js" / "modules" / "process_fields_config_manager_v7.js").read_text(encoding="utf-8")
    assert "sincronizarLayoutEditor_v7" in js
    assert 'dataset.processConfigKind === "header"' in js


def test_js_renderiza_linha_sozinha_com_quebra():
    js = (ROOT / "static" / "js" / "new_user" / "06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert 'field.occupation === "alone"' in js
    assert "process-line-break-v1" in js


def test_js_linha_inteira_preenche_resto_da_linha_sem_quebrar():
    js = (ROOT / "static" / "js" / "new_user" / "06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert 'field.occupation === "full"' in js
    assert 'classList.add("process-field-fill-row-v1")' in js
    assert "relayoutProcessGridV1(dynamicProcessEditGridEl)" in js
    assert "fitFillRowFieldsV1(gridEl)" in js
    assert "${trackIndex + 1} / -1" in js


def test_guardar_campos_adicionais_preserva_layout_gravado():
    import json

    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    import appgenesis.services.process_settings.additional_field_service as svc

    cfg = {
        "additional_fields": [
            {"key": "custom_responsavel", "label": "Responsável", "field_type": "nome", "auto_fill": "utilizador_logado"},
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
            {"key": "custom_responsavel", "label": "Responsável", "field_type": "nome"},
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


def test_tipo_texto_longo_disponivel_e_preservado_no_normalizador():
    from appgenesis.services.process_settings.normalizers import ADDITIONAL_FIELD_TYPES

    assert any(item["key"] == "longtext" and item["label"] == "Texto longo" for item in ADDITIONAL_FIELD_TYPES)
    out = normalize_menu_process_additional_fields([{"key": "custom_obs", "label": "Observacoes", "field_type": "longtext"}])
    assert out[0]["field_type"] == "longtext"


def test_texto_longo_sem_ocupacao_fica_sozinho_e_normal_gravado():
    raw = [
        {"key": "custom_letra", "label": "Letra", "field_type": "longtext"},
        {"key": "custom_resumo", "label": "Resumo", "field_type": "longtext", "occupation": "normal"},
        {"key": "custom_texto", "label": "Texto", "field_type": "text"},
    ]
    out = {f["key"]: f for f in normalize_menu_process_additional_fields(raw)}
    assert out["custom_letra"]["occupation"] == "alone"
    assert out["custom_resumo"]["occupation"] == "normal"
    assert "occupation" not in out["custom_texto"]


def test_js_texto_longo_nao_forca_linha_inteira_fixa():
    js = (ROOT / "static" / "js" / "new_user" / "06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert 'classList.add("process-field-full-v1")' not in js


def test_js_linha_sozinha_quebras_acompanham_visibilidade_do_campo():
    js = (ROOT / "static" / "js" / "new_user" / "06_dynamic_process_card.js").read_text(encoding="utf-8")
    # quebras ligadas ao campo e ocultadas junto com ele
    assert "fieldContainerEl.lineBreaksV1 = [];" in js
    assert "fieldContainerEl.lineBreaksV1.push(breakBeforeEl);" in js
    assert "fieldContainerEl.lineBreaksV1.push(breakAfterEl);" in js
    assert 'breakEl.style.display = hidden ? "none" : "";' in js


def test_js_estado_inserido_apos_quebra_final_da_ancora():
    js = (ROOT / "static" / "js" / "new_user" / "06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert "const stateAfterEl = anchorBreaks.length ? anchorBreaks[anchorBreaks.length - 1] : stateAnchorEl;" in js
    assert "stateAfterEl.after(stateFieldEl);" in js
    assert "stateAnchorEl.after(stateFieldEl);" not in js
