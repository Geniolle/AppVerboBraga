"""E2 ligada à rota de eliminar: a rota recusa exatamente pelos motivos do serviço (paridade)."""
from appgenesis.services import process_record_save


def _codes(monkeypatch, record, *, scope="todos", user_id=5, action="eliminar"):
    monkeypatch.setattr(process_record_save, "record_scope_for_menu_v1", lambda *a, **k: scope)
    reasons = process_record_save._record_action_reasons_v1(
        object(), action=action, entity_id=1, user_id=user_id, menu_key="app_reporte", record=record,
    )
    return [r.code for r in reasons]


def test_inativo_proprio_pode_eliminar(monkeypatch):
    rec = {"created_by_user_id": 5, "state": "inativo", "section_key": "custom_reporte"}
    assert _codes(monkeypatch, rec) == []


def test_registo_ativo_recusa(monkeypatch):
    rec = {"created_by_user_id": 5, "state": "ativo", "section_key": "custom_reporte"}
    assert _codes(monkeypatch, rec) == ["REGISTO_ATIVO"]


def test_registo_de_outro_com_perfil_proprio_recusa(monkeypatch):
    rec = {"created_by_user_id": 9, "state": "inativo", "section_key": "custom_reporte"}
    assert _codes(monkeypatch, rec, scope="proprio") == ["REGISTO_DE_OUTRO"]


def test_dois_motivos(monkeypatch):
    rec = {"created_by_user_id": 9, "state": "ativo", "section_key": "custom_reporte"}
    assert _codes(monkeypatch, rec, scope="proprio") == ["REGISTO_DE_OUTRO", "REGISTO_ATIVO"]




def test_editar_de_outro_com_perfil_proprio_recusa(monkeypatch):
    rec = {"created_by_user_id": 9, "state": "ativo", "section_key": "custom_reporte"}
    assert _codes(monkeypatch, rec, scope="proprio", action="editar") == ["REGISTO_DE_OUTRO"]


def test_editar_registo_ativo_nao_recusa_por_estado(monkeypatch):
    rec = {"created_by_user_id": 5, "state": "ativo", "section_key": "custom_reporte"}
    assert _codes(monkeypatch, rec, action="editar") == []
