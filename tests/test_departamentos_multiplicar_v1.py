"""Departamentos (Definicoes): campo com Ocupacao = Multiplicar, ex.: cargos de cada departamento."""

from __future__ import annotations

import json

import pytest
from jinja2 import Environment, FileSystemLoader
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from starlette.datastructures import FormData

from appgenesis.admin_subprocesses.multiply_fields import group_multiply_fields_v1, read_multiply_rows_v1
from appgenesis.admin_subprocesses.registry import DEPARTAMENTOS_ADMIN_CONFIG
from appgenesis.admin_subprocesses.repositories.departments_repository import DepartmentsAdminRepository
from appgenesis.admin_subprocesses.service import build_admin_subprocess_state
from appgenesis.models.department import Department, DepartmentMembership

KEY = "quantity__sessoes__mult_custom_cargo"
NAME = "process_multi__mult_custom_cargo__custom_cargo"
RULE = {
    "key": "mult_custom_cargo", "label": "Cargo", "mode": "multiply", "repeated_field_keys": ["custom_cargo"],
    "header_key": "custom_departamentos", "max_items": 10, "unique_fields": ["custom_cargo"],
}
FIELDS = [("custom_nome_do_departamento", "Nome do departamento"), ("custom_cargo", "Cargo")]
SETTING = {
    "key": "sessoes",
    "additional_fields": [{"key": "custom_departamentos", "label": "Departamentos", "field_type": "header"}]
    + [{"key": key, "label": label, "field_type": "text", "size": 30} for key, label in FIELDS],
    "process_field_options": [{"key": key, "label": label, "field_type": "text", "size": 30} for key, label in FIELDS],
    "process_visible_field_rows": [{"field_key": key, "header_key": "custom_departamentos"} for key, _ in FIELDS],
    "process_quantity_fields": [RULE],
}
CONTEXT = {"entity_id": 1}


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Department.__table__.create(engine)
    DepartmentMembership.__table__.create(engine)
    with sessionmaker(bind=engine)() as session:
        yield session


def _repo():
    return DepartmentsAdminRepository(DEPARTAMENTOS_ADMIN_CONFIG)


def _save(db, values, edit_key=""):
    ok, reason, key = _repo().save_row(
        db, {"label": "Infantil", "dynamic_values": values}, context=CONTEXT, edit_key=edit_key
    )
    assert (ok, reason) == (True, "saved")
    return key


def _state(db, setting=SETTING, edit_key=""):
    return build_admin_subprocess_state(
        config=DEPARTAMENTOS_ADMIN_CONFIG, rows=_repo().list_rows(db, CONTEXT), edit_key=edit_key,
        menu_key="sessoes", sidebar_menu_settings=[setting],
    )


def _blocks(rule=RULE):
    return group_multiply_fields_v1(
        [{"key": key, "label": label, "field_type": "text", "size": 30} for key, label in FIELDS], [rule], "sessoes"
    )


def test_cargos_gravados_abrem_um_por_linha(db):
    key = _save(db, {KEY: json.dumps([{"custom_cargo": "Professor(a)"}, {"custom_cargo": "Monitor(a)"}])})
    block = _state(db, edit_key=key).resolved_dynamic_fields[1]
    assert (block["field_type"], block["label"]) == ("multiply", "Cargo")
    assert [row["custom_cargo"] for row in block["rows"]] == ["Professor(a)", "Monitor(a)"]


def test_formulario_mostra_linhas_com_mais_e_menos(db):
    key = _save(db, {KEY: json.dumps([{"custom_cargo": "Professor(a)"}, {"custom_cargo": "Monitor(a)"}])})
    env = Environment(loader=FileSystemLoader("templates"))
    macro = env.get_template("macros/admin_subprocess.html").module.render_admin_subprocess_dynamic_field
    html = str(macro(_state(db, edit_key=key).resolved_dynamic_fields[1]))
    rows = html[:html.index("<template")]
    assert rows.count(f'name="{NAME}"') == 2
    assert 'value="Professor(a)"' in rows and 'value="Monitor(a)"' in rows
    assert "data-admin-multiply-add" in rows and rows.count("data-admin-multiply-remove") == 2
    assert 'name="process_field__custom_cargo"' not in html


def test_cada_coluna_mostra_o_seu_titulo_quando_a_linha_tem_varios_campos():
    macro = Environment(loader=FileSystemLoader("templates")).get_template(
        "macros/admin_subprocess.html"
    ).module.render_admin_subprocess_dynamic_field
    acumula = {"key": "custom_acumula", "label": "Acumula no mesmo dia?", "field_type": "text", "size": 30}
    cargo = {"key": "custom_cargo", "label": "Cargo", "field_type": "text", "size": 30}
    rule = {**RULE, "repeated_field_keys": ["custom_cargo", "custom_acumula"]}

    def head(fields, rule):
        html = str(macro(group_multiply_fields_v1(fields, [rule], "sessoes")[0]))
        return html[:html.index("data-admin-multiply-rows")]

    varios = head([cargo, acumula], rule)
    assert "<span>Cargo</span><span>Acumula no mesmo dia?</span>" in varios and "<label>" not in varios
    um = head([cargo], RULE)
    assert "<label>Cargo</label>" in um and "admin-multiply-head-v1" not in um


def test_sem_regra_o_campo_continua_simples(db):
    state = _state(db, {**SETTING, "process_quantity_fields": []})
    assert [field["key"] for field in state.resolved_dynamic_fields] == [key for key, _ in FIELDS]


def test_regra_com_campo_de_outra_aba_e_ignorada():
    rule = {**RULE, "repeated_field_keys": ["custom_cargo", "custom_outro"]}
    assert all(field["field_type"] == "text" for field in _blocks(rule))


def test_pedido_ignora_linhas_vazias_e_corta_pelo_tamanho():
    form = FormData([(NAME, " Professor(a) "), (NAME, ""), (NAME, "x" * 40)])
    values, error = read_multiply_rows_v1(form, _blocks())
    assert error == ""
    assert json.loads(values[KEY]) == [{"custom_cargo": "Professor(a)"}, {"custom_cargo": "x" * 30}]


def test_cargo_repetido_e_recusado_quando_e_chave_unica():
    form = FormData([(NAME, "Monitor(a)"), (NAME, "monitor(a)")])
    values, error = read_multiply_rows_v1(form, _blocks())
    assert values == {} and "linha 2" in error
    assert read_multiply_rows_v1(form, _blocks({**RULE, "unique_fields": []}))[1] == ""


def test_mais_linhas_do_que_o_maximo_e_recusado():
    form = FormData([(NAME, f"Cargo {n}") for n in range(11)])
    assert "máximo é 10" in read_multiply_rows_v1(form, _blocks())[1]


def test_limpar_apaga_e_pedido_sem_o_bloco_mantem(db):
    rows = json.dumps([{"custom_cargo": "Professor(a)"}], ensure_ascii=False)
    key = _save(db, {KEY: rows})
    _save(db, {"custom_descricao": "Outra"}, key)  # quem nao envia o bloco nao apaga
    assert json.loads(db.scalar(select(Department.dynamic_values)))[KEY] == rows
    values, _error = read_multiply_rows_v1(FormData([(NAME, "")]), _blocks())
    _save(db, values, key)
    assert db.scalar(select(Department.dynamic_values)) is None


def test_alteracao_pelo_adam_mantem_os_cargos(db):
    # O Adam reenvia todos os valores da linha (department.set_status / update_description).
    rows = json.dumps([{"custom_cargo": "Bateria"}])
    key = _save(db, {KEY: rows})
    row = _repo().get_for_edit(db, key, CONTEXT)
    _save(db, {k: v for k, v in row["values"].items() if k not in {"label", "description", "status"}}, key)
    assert json.loads(db.scalar(select(Department.dynamic_values))) == {KEY: rows}
