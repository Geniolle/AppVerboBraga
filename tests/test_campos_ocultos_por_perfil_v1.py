"""Processo de lista: campos fora do Objeto do perfil, auto_fill gravado e preenchimento na edicao."""

from pathlib import Path

from starlette.datastructures import FormData

from appgenesis.routes.profile.handlers import process_data

ROOT = Path(__file__).resolve().parents[1]

PROCESS_SETTING = {
    "process_field_options": [
        {"key": "custom_resumo", "label": "Resumo", "field_type": "text", "is_required": True},
        {"key": "custom_responsavel", "label": "Responsável", "field_type": "nome", "auto_fill": "utilizador_logado"},
        {"key": "custom_status", "label": "Status incidente", "field_type": "list"},
        {"key": "custom_resolucao", "label": "Resolução do incidente", "field_type": "longtext", "is_required": True},
    ],
}


class _FakeSession:
    def commit(self):
        pass


def _save(monkeypatch, *, action, levels, submitted, stored=None):
    captured = {}

    def _capture(session, **kwargs):
        captured.update(kwargs["values"])
        return True

    monkeypatch.setattr(process_data, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    monkeypatch.setattr(process_data, "others_record_locked_v1", lambda *a, **k: False)
    monkeypatch.setattr(process_data, "object_field_levels_v1", lambda *a, **k: levels)
    monkeypatch.setattr(process_data, "others_readonly_field_keys_v1", lambda *a, **k: set())
    monkeypatch.setattr(process_data, "_logged_user_full_name_v1", lambda *a, **k: "Utilizador Atual")
    monkeypatch.setattr(process_data, "get_process_record", lambda *a, **k: {"values": dict(stored or {})})
    monkeypatch.setattr(process_data, "create_process_record", _capture)
    monkeypatch.setattr(process_data, "update_process_record", _capture)
    response = process_data._save_entity_process_record(
        session=_FakeSession(),
        submitted_form=FormData([(f"process_field__{key}", value) for key, value in submitted.items()]),
        process_setting=PROCESS_SETTING,
        menu_key="app_reporte",
        section_key="",
        section_field_keys=[field["key"] for field in PROCESS_SETTING["process_field_options"]],
        history_action=action,
        record_id="1" if action == "update" else "",
        entity_id=1,
        user_id=1,
    )
    return captured, response.headers["location"]


def test_campo_obrigatorio_oculto_pelo_perfil_nao_bloqueia_a_criacao(monkeypatch):
    saved, location = _save(
        monkeypatch,
        action="create",
        levels={"custom_resumo": True, "custom_responsavel": True},
        submitted={"custom_resumo": "Aula"},
    )
    assert "profile_error" not in location
    assert saved == {"custom_resumo": "Aula", "custom_responsavel": "Utilizador Atual"}


def test_campo_oculto_mantem_o_gravado_mesmo_que_seja_enviado(monkeypatch):
    stored = {"custom_resumo": "Aula", "custom_status": "Concluído", "custom_resolucao": "Resolvido"}
    saved, location = _save(
        monkeypatch,
        action="update",
        levels={"custom_resumo": True},
        submitted={"custom_resumo": "Aula 2", "custom_status": "Em espera"},
        stored=stored,
    )
    assert "profile_error" not in location
    assert saved["custom_resumo"] == "Aula 2"
    assert saved["custom_status"] == "Concluído"
    assert saved["custom_resolucao"] == "Resolvido"


def test_editar_nao_troca_o_utilizador_gravado_pelo_logado(monkeypatch):
    stored = {"custom_resumo": "Aula", "custom_responsavel": "Autor", "custom_resolucao": "x"}
    saved, _ = _save(
        monkeypatch,
        action="update",
        levels=None,
        submitted={"custom_resumo": "Aula", "custom_responsavel": "Forjado", "custom_resolucao": "x"},
        stored=stored,
    )
    assert saved["custom_responsavel"] == "Autor"


def _js(name):
    return (ROOT / "static/js/new_user" / name).read_text(encoding="utf-8")


def test_lista_edita_com_todos_os_campos_incluindo_os_ocultos_por_regra():
    card = _js("06_dynamic_process_card.js")
    start = card.index("closeDynamicProcessInlineFormV1();\n    // Escondido por atributo")
    list_block = card[start : card.index("if (historyProcessMode) {", start)]
    # A lista junta os campos da secao (incluindo os ocultos por regra) aos campos repetidos por Multiplicar.
    assert "sectionFields: listSectionFields" in list_block
    assert "const listSectionFields = [\n      ...sectionFieldsWithRules," in card
    assert "openDynamicProcessCreateInlineV2(sectionFieldsWithRules" in list_block
    assert "      sectionFields,\n" not in list_block


def test_ecra_mostra_o_valor_gravado_no_auto_fill_ao_editar():
    lists = _js("04_dynamic_process_lists.js")
    start = lists.index("function applyAutoFillLoggedUserV2(")
    body = lists[start : lists.index("\n}\n", start)]
    assert "savedValuesV1" in body
    assert 'value === "update"' in body
