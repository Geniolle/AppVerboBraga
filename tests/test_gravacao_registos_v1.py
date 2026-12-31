"""Regras de gravacao fora do formulario do site: servem o site e o app. docs/specs/gravacao-registos-v1.md"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
import test_api_app_v1 as api

from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.services import process_record_save as service
from appgenesis.services.process_records_service import get_process_record, list_process_records

ROOT = Path(__file__).resolve().parents[1]
factory = api.factory


def _submitted(**values):
    fields = {api.DEPT: "Louvor", api.ROOM: "Sala C", api.DAY: "2027-02-01", **values}
    return {f"process_field__{key}": value for key, value in fields.items()}


def _save(session, user_id, submitted, *, action="create", record_id="", section=api.TAB):
    """O caminho que o app vai usar: contexto primeiro, gravar depois, so com dicionarios."""
    settings = get_sidebar_menu_settings(session, active_entity_id=1)
    context = service.prepare_process_save_v1(
        session, process_setting=next(row for row in settings if row["key"] == api.MENU), menu_key=api.MENU,
        section_key=section, view_section_key="", history_action=action, entity_id=1, user_id=user_id,
    )
    if isinstance(context, service.SaveResult):
        return context
    return service.save_process_record_v1(
        session=session, submitted=submitted, process_setting=context.process_setting, menu_key=api.MENU,
        section_key=section, section_field_keys=context.section_field_keys, history_action=context.history_action,
        record_id=record_id, entity_id=1, user_id=user_id, menu_settings=settings,
    )


def _values(session, record_id):
    session.expire_all()
    return get_process_record(session, entity_id=1, menu_key=api.MENU, record_id=record_id)["values"]


@pytest.mark.parametrize("name", ["process_record_save", "process_field_rules"])
def test_regras_nao_conhecem_http(name):
    tree = ast.parse((ROOT / f"appgenesis/services/{name}.py").read_text(encoding="utf-8"))
    modules = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    modules += [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
    assert not [module for module in modules if module.startswith(("fastapi", "starlette", "appgenesis.routes"))]


@pytest.mark.parametrize(("action", "expected"), [
    ("delete", "eliminar"), ("update", "editar"), ("toggle_status", "editar"), ("create", "criar"), ("", "criar"),
    ("outra", "criar"),
])
def test_permissao_exigida_por_acao(action, expected):
    assert service.required_action_v1(action) == expected


def test_criar_com_dicionario_devolve_o_id_do_registo(factory):
    with factory() as session:
        result = _save(session, api.LIDER, _submitted(**{api.DEPT: "Crianças"}))
        assert result.ok and result.message == "Registo criado com sucesso."
        assert _values(session, result.record_id)[api.ROOM] == "Sala C"


@pytest.mark.xfail(strict=True, reason="pendente: funcao sem departamento e cargo abre gravacao a todos; obrigar departamento e cargo nas funcoes")
def test_lider_nao_grava_fora_do_seu_departamento(factory):
    with factory() as session:
        created = _save(session, api.LIDER, _submitted())
        edited = _save(session, api.LIDER, _submitted(), action="update", record_id=factory.ids["louvor"])
        assert (created.ok, created.record_id) == (False, "") and "departamentos" in created.message
        assert (edited.ok, edited.message) == (False, "Registo não encontrado.")
        assert _values(session, factory.ids["louvor"])[api.ROOM] == "Sala B"


def test_colaborador_so_altera_o_que_o_perfil_deixa(factory):
    # O Objeto do perfil so deixa ver: a Sala nao muda, e a Nota escondida nao se perde nem se revela.
    with factory() as session:
        result = _save(session, api.COLABORADOR, _submitted(**{api.ROOM: "Outra", api.DAY: "2027-01-10"}),
                       action="update", record_id=factory.ids["meu"])
        assert not result.ok and result.message.startswith("Sem permissão para alterar:") and "Nota" not in result.message
        assert _values(session, factory.ids["meu"])[api.ROOM] == "Sala A"


def test_registo_de_outra_entidade_nao_existe(factory):
    with factory() as session:
        result = _save(session, api.ADMIN, _submitted(), action="update", record_id=factory.ids["outra"])
        assert (result.ok, result.message) == (False, "Registo não encontrado.")


def test_eliminar_exige_registo_inativo(factory):
    with factory() as session:
        record_id = factory.ids["louvor"]
        assert _save(session, api.ADMIN, {}, action="delete", record_id=record_id).message == "Só se eliminam registos inativos."
        assert _save(session, api.ADMIN, {"history_record_state": "inativo"}, action="toggle_status", record_id=record_id).ok
        assert _save(session, api.ADMIN, {}, action="delete", record_id=record_id).ok
        assert get_process_record(session, entity_id=1, menu_key=api.MENU, record_id=record_id) is None


def test_aba_escondida_e_recusada_antes_de_gravar(factory, monkeypatch):
    monkeypatch.setattr(service, "hidden_tab_keys_v1", lambda *args, **kwargs: {api.TAB})
    with factory() as session:
        assert _save(session, api.ADMIN, _submitted()).message == "Sem acesso a esta aba."
        assert _save(session, api.ADMIN, _submitted(), section="").message == "Sem campos configurados para esta aba."


def test_aba_toda_vazia_avisa_em_vez_de_dar_erro(factory):
    empty = _submitted(**{api.DEPT: "", api.ROOM: "", api.DAY: ""})
    with factory() as session:
        before = len(list_process_records(session, entity_id=1, menu_key=api.MENU))
        created = _save(session, api.ADMIN, empty)
        assert created == service.SaveResult(False, "Preencha pelo menos um campo.")
        edited = _save(session, api.ADMIN, empty, action="update", record_id=factory.ids["louvor"])
        assert edited == service.SaveResult(False, "Preencha pelo menos um campo.")
        assert len(list_process_records(session, entity_id=1, menu_key=api.MENU)) == before
        assert _values(session, factory.ids["louvor"])[api.ROOM] == "Sala B"
