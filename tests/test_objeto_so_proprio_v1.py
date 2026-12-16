"""Objeto "menu.campo:c": alterar so no proprio registo (quem criou); registo fechado com campo oculto."""

from pathlib import Path

from jinja2 import Environment
from starlette.datastructures import FormData

from appgenesis.routes.profile.handlers import process_data
from appgenesis.routes.profile.handlers.auth_profile import compose_objeto_tokens_v1
from appgenesis.services import access_filter as af

ROOT = Path(__file__).resolve().parents[1]


def _with_objeto(monkeypatch, objeto):
    class _S:
        def execute(self, *a, **k):
            class R:
                def scalar_one_or_none(self):
                    return "default"

                def scalar(self):
                    return 1001

            return R()

    class _Repo:
        def __init__(self, *a, **k):
            pass

        def list_rows(self, *a, **k):
            return [{"key": "p", "status": "ativo", "menu_origin": "app_reporte",
                     "authorization_level": "v2:exibir,editar", "objeto": objeto}]

    monkeypatch.setattr(af, "_user_functions_v1", lambda *a, **k: (False, set(), {"p"}))
    monkeypatch.setattr(af, "AuthorizationProfileAdminRepository", _Repo)
    return _S()


def test_token_c_altera_so_no_proprio_registo(monkeypatch):
    session = _with_objeto(monkeypatch, "app_reporte.custom_resumo:c,app_reporte.custom_status")
    kwargs = {"entity_id": 1, "user_id": 4, "menu_key": "app_reporte"}
    assert af.object_field_levels_v1(session, **kwargs) == {"custom_resumo": True, "custom_status": True}
    assert af.others_readonly_field_keys_v1(session, **kwargs) == {"custom_resumo"}
    assert af.own_readonly_field_keys_v1(session, **kwargs) == set()


def test_linhas_recebem_o_bloqueio_conforme_quem_criou(monkeypatch):
    session = _with_objeto(monkeypatch, "app_reporte.custom_resumo:c,app_reporte.custom_status:p")
    rows = [{"created_by_user_id": 4}, {"created_by_user_id": 9}]
    af.apply_record_field_locks_v1(session, rows, entity_id=1, user_id=4, menu_key="app_reporte")
    assert rows[0]["own_readonly_keys"] == ["custom_status"]
    assert rows[1]["own_readonly_keys"] == ["custom_resumo"]


def test_editor_compoe_os_tokens():
    assert compose_objeto_tokens_v1(
        view=["m.a", "m.b", "m.c", "m.d"], edit=["m.a", "m.c", "m.d"], own=["m.c"], others=["m.d"]
    ) == "m.a,m.b:v,m.c:c,m.d:p"


def test_editor_mostra_e_preserva_os_tres_modos():
    macro = (ROOT / "templates/macros/admin_subprocess.html").read_text(encoding="utf-8")
    start = macro.index('{% if field.field_type == "select" and field.multiple and field.object_levels %}')
    block = macro[start : macro.index('{% elif field.field_type == "select" and field.multiple %}', start)] + "{% endif %}"
    html = Environment().from_string(block).render(
        field={"field_type": "select", "multiple": True, "object_levels": True, "key": "objeto",
               "input_name": "auth_profile_objeto", "label": "Objeto",
               "options": [("m.a", "A"), ("m.b", "B"), ("m.c", "C"), ("m.d", "D")]},
        value="m.a,m.b:v,m.c:c,m.d:p",
    )

    def _sent(name):
        import re

        return [
            value
            for value, tail in re.findall(rf'name="{name}" value="([^"]+)"([^>]*)>', html)
            if "checked" in tail or 'type="hidden"' in tail
        ] + re.findall(rf'type="hidden" name="{name}" value="([^"]+)"', html)

    assert compose_objeto_tokens_v1(
        view=_sent("auth_profile_objeto"),
        edit=_sent("auth_profile_objeto_editar"),
        own=_sent("auth_profile_objeto_proprio"),
        others=_sent("auth_profile_objeto_outros"),
    ) == "m.a,m.b:v,m.c:c,m.d:p"


RULE = {"trigger_field": "custom_status", "field_key": "custom_resumo", "operator": "equals",
        "trigger_value": "Concluído", "effect": "readonly"}
SETTING = {
    "process_record_status_field_key": "custom_estado",
    "process_subsequent_fields": [RULE],
    "process_field_options": [
        {"key": "custom_resumo", "label": "Resumo", "field_type": "text", "is_required": True},
        {"key": "custom_status", "label": "Status", "field_type": "list"},
    ],
}


class _Session:
    def commit(self):
        pass


def _save(monkeypatch, *, levels, others, stored, submitted, action="update", creator=9, locked=False):
    captured = {}
    monkeypatch.setattr(process_data, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    monkeypatch.setattr(process_data, "object_field_levels_v1", lambda *a, **k: levels)
    monkeypatch.setattr(process_data, "own_readonly_field_keys_v1", lambda *a, **k: set())
    monkeypatch.setattr(process_data, "others_readonly_field_keys_v1", lambda *a, **k: set(others))
    monkeypatch.setattr(process_data, "others_record_locked_v1", lambda *a, **k: locked)
    monkeypatch.setattr(
        process_data, "get_process_record",
        lambda *a, **k: {"values": dict(stored), "created_by_user_id": creator},
    )

    def _capture(session, **kwargs):
        captured.update(kwargs.get("values") or {})
        return True

    monkeypatch.setattr(process_data, "update_process_record", _capture)
    response = process_data._save_entity_process_record(
        session=_Session(),
        submitted_form=FormData(
            [(f"process_field__{k}", v) for k, v in submitted.items()]
            + [("history_record_state", "inativo")]
        ),
        process_setting=SETTING,
        menu_key="app_reporte",
        section_key="",
        section_field_keys=["custom_resumo", "custom_status"],
        history_action=action,
        record_id="1",
        entity_id=1,
        user_id=4,
    )
    return captured, response.headers["location"]


LEADER = {"custom_resumo": True, "custom_status": True, "custom_estado": True}


def test_no_registo_de_outro_o_campo_nao_muda(monkeypatch):
    stored = {"custom_resumo": "Aula", "custom_status": "Em espera"}
    saved, location = _save(monkeypatch, levels=LEADER, others=["custom_resumo"], stored=stored,
                            submitted={"custom_resumo": "Outra", "custom_status": "Concluído"})
    assert "profile_error" in location and saved == {}
    saved, location = _save(monkeypatch, levels=LEADER, others=["custom_resumo"], stored=stored,
                            submitted={"custom_resumo": "Aula", "custom_status": "Concluído"})
    assert saved == {"custom_resumo": "Aula", "custom_status": "Concluído"}


def test_campo_so_leitura_vazio_nao_e_obrigatorio(monkeypatch):
    saved, location = _save(monkeypatch, levels=LEADER, others=["custom_resumo"], stored={},
                            submitted={"custom_status": "Em análise"})
    assert "profile_error" not in location
    assert saved == {"custom_status": "Em análise"}


def test_no_proprio_registo_altera_tudo(monkeypatch):
    saved, _ = _save(monkeypatch, levels=LEADER, others=["custom_resumo"], creator=4,
                     stored={"custom_resumo": "Aula"}, submitted={"custom_resumo": "Outra"})
    assert saved["custom_resumo"] == "Outra"


def test_ativar_inativar_registo_de_outro_nao_e_recusado(monkeypatch):
    saved, location = _save(monkeypatch, levels=LEADER, others=["custom_resumo"], action="toggle_status",
                            stored={"custom_resumo": "Aula"}, submitted={"custom_resumo": "Forjada"})
    assert "profile_error" not in location
    assert saved["custom_resumo"] == "Aula"


def test_registo_concluido_fica_fechado_mesmo_sem_ver_o_status(monkeypatch):
    saved, _ = _save(monkeypatch, levels={"custom_resumo": True}, others=[], creator=4,
                     stored={"custom_resumo": "Aula", "custom_status": "Concluído"},
                     submitted={"custom_resumo": "Alterado"})
    assert saved == {"custom_resumo": "Aula", "custom_status": "Concluído"}


def test_browser_respeita_bloqueios():
    lists = (ROOT / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    start = lists.index("function applyProcessReadonlyRulesV3(")
    body = lists[start : lists.index("\n}\n", start)]
    assert "savedValues[fieldKey]" in body and "currentValues[fieldKey]" in body
    assert 'contains("process-field-object-readonly-v1")' in body
    start = lists.index("function openDynamicProcessCreateInlineV2(")
    assert "applyOwnReadonlyFieldsV2(dynamicProcessEditFormEl, null)" in lists[start : lists.index("\n}\n", start)]


def test_editor_oferece_o_estado_do_registo():
    from appgenesis.services.profile import resolve_auth_object_options_v1

    settings = [{
        "key": "app_reporte",
        "process_record_state_enabled": True,
        "process_record_status_field_key": "custom_estado",
        "process_field_options": [{"key": "custom_data", "label": "Data"}],
        "process_visible_field_rows": [{"field_key": "custom_data", "header_key": "aba"}],
    }]
    options, groups = resolve_auth_object_options_v1(settings, ["app_reporte:aba", "app_reporte:todos"])
    assert ("app_reporte.custom_estado", "Estado") in options
    assert ("app_reporte.custom_estado", "app_reporte:todos") in groups


def test_editor_abre_na_sessao_atual_do_menu_gravado():
    js = (ROOT / "static/js/modules/auth_profile_menu_origin_filter_v1.js").read_text(encoding="utf-8")
    assert "defaultSelected" in js


def test_registo_de_outro_so_consulta_quando_todos_os_campos_sao_c(monkeypatch):
    session = _with_objeto(monkeypatch, "app_reporte.custom_resumo:c,app_reporte.custom_status:c")
    rows = [{"created_by_user_id": 4}, {"created_by_user_id": 9}]
    af.apply_record_field_locks_v1(session, rows, entity_id=1, user_id=4, menu_key="app_reporte")
    assert "row_read_only" not in rows[0]
    assert rows[1]["row_read_only"] is True


def test_campo_alteravel_em_registos_de_outros_mantem_o_editar(monkeypatch):
    session = _with_objeto(monkeypatch, "app_reporte.custom_resumo:c,app_reporte.custom_status")
    assert not af.others_record_locked_v1(session, entity_id=1, user_id=4, menu_key="app_reporte")


def test_servidor_recusa_alterar_inativar_e_eliminar_registo_de_outro(monkeypatch):
    for action in ("update", "toggle_status", "delete"):
        saved, location = _save(monkeypatch, levels=LEADER, others=[], action=action, locked=True,
                                stored={"custom_resumo": "Aula"}, submitted={"custom_resumo": "Outra"})
        assert "profile_error" in location and saved == {}


def test_browser_fecha_o_registo_de_outro():
    lists = (ROOT / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    cell = lists.split("function createDynamicProcessListActionsCellV5(", 1)[1].split("\nfunction ", 1)[0]
    assert cell.count("!row.row_read_only") == 2
    form = lists.split("function populateDynamicProcessListFormV5(", 1)[1].split("\nfunction ", 1)[0]
    assert "dynamicProcessSubmitBtnEl.hidden = isViewOnly" in form
    create = lists.split("function openDynamicProcessCreateInlineV2(", 1)[1].split("\nfunction ", 1)[0]
    assert "applyDynamicProcessViewLockV1(dynamicProcessEditFormEl, false)" in create


def test_botao_oculto_nao_e_reposto_pelo_css():
    css = (ROOT / "static/css/new_user/08_admin_forms_buttons.css").read_text(encoding="utf-8")
    assert '.profile-edit-actions > button[type="submit"][hidden]' in css
