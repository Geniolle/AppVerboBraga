"""Registos sem duplicados e estado mudado ao editar o registo (sem botao na lista)."""

from pathlib import Path

import pytest
from starlette.datastructures import FormData

from appgenesis.routes.profile.handlers import process_data
from appgenesis.services.unique_records import has_duplicate_v1, normalize_unique_fields_v1

ROOT = Path(__file__).resolve().parents[1]
KEYS = ["custom_data", "custom_sala", "custom_responsavel"]
SETTING = {
    "menu_config": {"unique_fields": KEYS},
    "process_record_status_field_key": "custom_estado",
    "process_field_options": [
        {"key": "custom_data", "label": "Data", "field_type": "text"},
        {"key": "custom_sala", "label": "Sala", "field_type": "list"},
        {"key": "custom_responsavel", "label": "Responsável", "field_type": "text"},
        {"key": "custom_status", "label": "Status", "field_type": "list"},
    ],
}
BASE = {"custom_data": "2026-12-13", "custom_sala": "Sala 1", "custom_responsavel": "Ana"}
ALL = {key: True for key in (*KEYS, "custom_status", "custom_estado")}
NO_STATE = {key: True for key in KEYS}


def _record(record_id, state="ativo", **values):
    return {"record_id": record_id, "state": state, "values": {**BASE, **values}, "created_by_user_id": 9}


def _save(monkeypatch, *, records, submitted=None, action="create", record_id="", levels=ALL, extra=(), setting=SETTING):
    saved = {}
    monkeypatch.setattr(process_data, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    monkeypatch.setattr(process_data, "others_record_locked_v1", lambda *a, **k: False)
    monkeypatch.setattr(process_data, "object_field_levels_v1", lambda *a, **k: levels)
    monkeypatch.setattr(process_data, "own_readonly_field_keys_v1", lambda *a, **k: set())
    monkeypatch.setattr(process_data, "others_readonly_field_keys_v1", lambda *a, **k: set())
    monkeypatch.setattr(
        process_data, "get_process_record",
        lambda *a, **k: next((r for r in records if r["record_id"] == k["record_id"]), None),
    )
    monkeypatch.setattr(process_data, "list_process_records", lambda *a, **k: [r for r in records if r["state"] == "ativo"])
    monkeypatch.setattr(process_data, "create_process_record", lambda session, **k: saved.update(k))
    monkeypatch.setattr(process_data, "update_process_record", lambda session, **k: saved.update(k) or True)

    class _Session:
        def commit(self):
            pass

    response = process_data._save_entity_process_record(
        session=_Session(),
        submitted_form=FormData(
            [(f"process_field__{k}", v) for k, v in {**BASE, **(submitted or {})}.items()] + list(extra)
        ),
        process_setting=setting,
        menu_key="app_reporte",
        section_key="",
        section_field_keys=[*KEYS, "custom_status"],
        history_action=action,
        record_id=record_id,
        entity_id=1,
        user_id=4,
    )
    return saved, response.headers["location"]


def test_criar_repetido_e_recusado(monkeypatch):
    saved, location = _save(monkeypatch, records=[_record("1")], submitted={"custom_sala": "sala 1"})
    assert saved == {} and "profile_error" in location


def test_outro_responsavel_e_aceite(monkeypatch):
    saved, location = _save(monkeypatch, records=[_record("1")], submitted={"custom_responsavel": "Rui"})
    assert saved and "profile_error" not in location


def test_editar_o_proprio_registo_e_aceite(monkeypatch):
    saved, _ = _save(monkeypatch, records=[_record("1")], action="update", record_id="1")
    assert saved


def test_inativo_nao_conta(monkeypatch):
    saved, _ = _save(monkeypatch, records=[_record("1", state="inativo")])
    assert saved


def test_reativar_para_repetido_e_recusado(monkeypatch):
    records = [_record("1"), _record("2", state="inativo")]
    saved, location = _save(monkeypatch, records=records, action="update", record_id="2",
                            extra=[("process_state", "ativo")])
    assert saved == {} and "profile_error" in location


def test_duplicado_antigo_continua_editavel(monkeypatch):
    records = [_record("1"), _record("2")]
    saved, _ = _save(monkeypatch, records=records, action="update", record_id="2",
                     submitted={"custom_status": "Concluído"})
    assert saved["values"]["custom_status"] == "Concluído"


@pytest.mark.parametrize("state, expected", [("inativo", "inativo"), ("ativo", "ativo")])
def test_seletor_estado_grava_o_estado(monkeypatch, state, expected):
    saved, _ = _save(monkeypatch, records=[_record("1")], action="update", record_id="1",
                     extra=[("process_state", state)])
    assert saved["state"] == expected


def test_sem_seletor_o_estado_nao_muda(monkeypatch):
    saved, _ = _save(monkeypatch, records=[_record("1", state="inativo")], action="update", record_id="1")
    assert saved["state"] is None


def test_quem_nao_ve_o_estado_nao_o_muda(monkeypatch):
    saved, _ = _save(monkeypatch, records=[_record("1")], action="update", record_id="1", levels=NO_STATE,
                     extra=[("process_state", "inativo")])
    assert saved["state"] is None
    saved, location = _save(monkeypatch, records=[_record("1")], action="toggle_status", record_id="1",
                            levels=NO_STATE, extra=[("history_record_state", "inativo")])
    assert saved == {} and "profile_error" in location


@pytest.mark.parametrize("deleted, outcome", [(True, "profile_success"), (False, "profile_error")])
def test_eliminar_nao_cria_registo(monkeypatch, deleted, outcome):
    monkeypatch.setattr(process_data, "delete_process_record", lambda *a, **k: deleted)
    saved, location = _save(monkeypatch, records=[], action="delete", record_id="1")
    assert saved == {} and outcome in location


@pytest.mark.parametrize("action, off", [("update", "editar"), ("delete", "eliminar")])
def test_acao_desligada_na_aba_do_registo_e_recusada(monkeypatch, action, off):
    deleted = []
    monkeypatch.setattr(process_data, "delete_process_record", lambda *a, **k: deleted.append(1) or True)
    setting = {**SETTING, "menu_config": {**SETTING.get("menu_config", {}), "list_actions_off": {"sala": [off]}}}
    saved, location = _save(
        monkeypatch, records=[{**_record("1"), "section_key": "sala"}], action=action, record_id="1", setting=setting
    )
    assert saved == {} and deleted == [] and "profile_error" in location


def test_regra_sem_campos_ou_sem_valores_nao_bloqueia():
    assert normalize_unique_fields_v1([" A ", "a", ""]) == ["a"]
    assert not has_duplicate_v1(["custom_data"], {}, [{"record_id": "1", "state": "ativo", "values": {}}])


def test_lista_sem_botao_de_inativar():
    lists = (ROOT / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    assert "submitDynamicProcessListRecordStateV1" not in lists
    start = lists.index("function createDynamicProcessListActionsCellV5(")
    assert "Inativar" not in lists[start : lists.index("\n}\n", start)]
    body = lists[start : lists.index("\n}\n", start)]
    assert 'copyStateSelectEl.value = "ativo"' in body
