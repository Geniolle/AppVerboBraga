"""Chave única do grupo Multiplicar (Configuração dos campos) e linhas de departamento com 4 campos."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntitySequence
from appgenesis.services import contactos_view as cv
from appgenesis.services import department_memberships as dm
from appgenesis.services.process_settings.additional_field_service import _sync_multiply_group_rule_v1
from appgenesis.services.process_settings.multiply_link import (
    find_duplicate_unique_row_v1,
    multiply_unique_duplicate_message_v1,
)

KEYS = ["custom_departamento", "custom_funcao", "custom_disponibilidade_mensal", "custom_ligacao_de_escala"]


# ###################################################################################
# (1) DETECAO DE LINHA REPETIDA
# ###################################################################################
def test_combinacao_repetida_devolve_numero_da_linha():
    items = [
        {"custom_departamento": "Crianças", "custom_funcao": "Colaborador"},
        {"custom_departamento": "Crianças", "custom_funcao": "Líder"},
        {"custom_departamento": "crianças ", "custom_funcao": "colaborador"},
    ]
    assert find_duplicate_unique_row_v1(items, KEYS[:2]) == 3


def test_mesmo_departamento_com_cargo_diferente_e_permitido():
    items = [
        {"custom_departamento": "Crianças", "custom_funcao": "Colaborador"},
        {"custom_departamento": "Crianças", "custom_funcao": "Líder"},
    ]
    assert find_duplicate_unique_row_v1(items, KEYS[:2]) == 0


def test_linhas_vazias_e_sem_chave_nao_contam():
    assert find_duplicate_unique_row_v1([{}, {}], KEYS[:2]) == 0
    assert find_duplicate_unique_row_v1([{"a": "1"}, {"a": "1"}], []) == 0


def test_mensagem_indica_linha_e_campos():
    message = multiply_unique_duplicate_message_v1("Departamento", ["Departamento", "Cargo"], 2)
    assert "linha 2" in message and "Departamento + Cargo" in message


# ###################################################################################
# (2) CONFIGURACAO: unique_fields NA REGRA DO GRUPO
# ###################################################################################
def test_regra_grava_chave_unica_so_com_campos_do_grupo():
    config: dict = {}
    _sync_multiply_group_rule_v1(
        config, "custom_departamento", "Departamento", KEYS, True, "h", "", "", [], ["custom_funcao", "outro"]
    )
    assert config["process_quantity_fields"][0]["unique_fields"] == ["custom_funcao"]


def test_regra_sem_chave_unica_no_pedido_preserva_a_gravada():
    config = {"process_quantity_fields": [{"key": "mult_custom_departamento", "unique_fields": KEYS[:2]}]}
    _sync_multiply_group_rule_v1(config, "custom_departamento", "Departamento", KEYS, True, "h")
    assert config["process_quantity_fields"][0]["unique_fields"] == KEYS[:2]


# ###################################################################################
# (3) CONTACTOS: DEPARTAMENTO + CARGO REPETIDO E RECUSADO
# ###################################################################################
@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    for table in (Department.__table__, EntityDepartmentMembership.__table__, EntitySequence.__table__):
        table.create(engine)
    with sessionmaker(bind=engine)() as session:
        session.add(Department(id=1, entity_id=1, name="Crianças", is_active=True))
        session.add(
            EntityDepartmentMembership(
                entity_id=1, id=1, entity_member_id=97, department_id=1, role_name=dm.LEADER_ROLE, is_active=True
            )
        )
        session.flush()
        yield session


def test_departamento_e_cargo_repetidos_sao_recusados(db):
    with pytest.raises(ValueError, match="mais de uma linha"):
        dm.replace_member_departments(
            db, entity_id=1, entity_member_id=98,
            pairs=[("Crianças", "Colaborador"), ("Crianças", "Colaborador")],
            actor_entity_member_id=97,
        )


def test_mesmo_departamento_com_dois_cargos_e_gravado(db):
    dm.replace_member_departments(
        db, entity_id=1, entity_member_id=98,
        pairs=[("Crianças", "Colaborador"), ("Crianças", "Coordenador")],
        actor_entity_member_id=97,
    )
    assert len(dm.list_member_departments(db, entity_id=1, entity_member_id=98)) == 2


# ###################################################################################
# (4) CONTACTOS: LINHA COM OS CAMPOS DA REGRA (ORDEM DA CONFIGURACAO)
# ###################################################################################
def _member():
    return SimpleNamespace(
        id=5, legacy_member_id=None, profile_custom_fields={}, full_name="Ana", email="a@x.invalid",
        primary_phone="", birth_date=None, created_at=None, deleted_at=None,
    )


def test_linha_de_contactos_tem_os_quatro_campos_da_regra():
    rule = {"key": cv.DEPARTMENT_RULE_KEY, "repeated": KEYS}
    record = cv._to_record(_member(), None, {}, [rule], [("Crianças", "Colaborador", "Sempre", "João")])
    assert json.loads(record["values"][cv.DEPARTMENT_RULE_KEY]) == [dict(zip(KEYS, ["Crianças", "Colaborador", "Sempre", "João"]))]


def test_sem_regra_a_linha_fica_com_departamento_e_cargo():
    record = cv._to_record(_member(), None, {}, [], [("Crianças", "Colaborador", "Sempre", "João")])
    assert json.loads(record["values"][cv.DEPARTMENT_RULE_KEY]) == [
        {"custom_departamento": "Crianças", "custom_funcao": "Colaborador"}
    ]


def test_copia_antiga_gravada_nao_substitui_a_tabela_de_departamentos():
    member = _member()
    member.profile_custom_fields = {
        cv.MEMBRESIA_QUANTITY_PREFIX + cv.DEPARTMENT_RULE_KEY: json.dumps([{"custom_departamento": "Velho"}])
    }
    rule = {"key": cv.DEPARTMENT_RULE_KEY, "repeated": KEYS}
    record = cv._to_record(member, None, {}, [rule], [("Crianças", "Colaborador", "Sempre", "João")])
    assert json.loads(record["values"][cv.DEPARTMENT_RULE_KEY])[0]["custom_disponibilidade_mensal"] == "Sempre"


def test_contactos_departamento_e_cargo_editaveis_e_so_leitura_bloqueados():
    rule = {"key": cv.DEPARTMENT_RULE_KEY, "repeated_field_keys": KEYS, "read_only_fields": KEYS[2:]}
    setting = {
        "key": cv.CONTACTOS_VIEW_MENU_KEY,
        "process_quantity_fields": [rule],
        "process_additional_fields": [{"key": key} for key in KEYS],
    }
    cv.mark_contactos_readonly_fields(setting, [{"key": key} for key in KEYS])
    readonly = {item["key"] for item in setting["process_additional_fields"] if item.get("object_readonly")}
    assert readonly == set(KEYS[2:])


def test_gravar_contactos_le_departamento_e_cargo_pela_ordem_da_regra():
    raw = json.dumps([{"dep": "Crianças", "car": "Líder", "disp": "x"}])
    assert cv._department_pairs_from_json(raw, ["dep", "car", "disp"]) == [("Crianças", "Líder")]


# ###################################################################################
# (9) ABA DE MEUS DADOS SO COM CAMPOS DO GRUPO MULTIPLICAR
# ###################################################################################

def test_meus_dados_section_tab_comes_from_multiply_rule_header() -> None:
    # Todos os campos da aba no grupo Multiplicar: a aba continua a existir pelo cabecalho da regra.
    from pathlib import Path

    page_source = Path("appgenesis/services/page.py").read_text(encoding="utf-8")
    assert "profile_quantity_header_keys = [" in page_source
    assert "for header_key in profile_quantity_header_keys:\n        append_profile_header_section_v1(header_key)" in page_source


def test_meus_dados_template_marks_every_section_pane() -> None:
    # Restaurar a aba depois de gravar precisa do painel da aba antes de os blocos Multiplicar nascerem.
    from pathlib import Path

    html_text = Path("templates/new_user.html").read_text(encoding="utf-8")
    assert '{% for _section in profile_personal_sections %}<span hidden data-profile-section-pane="{{ _section.key }}"></span>{% endfor %}' in html_text


# ###################################################################################
# (10) REGRA ANTIGA COM OUTRA CHAVE (EX.: departamento_cargo DE CONTACTOS)
# ###################################################################################

def test_resolver_usa_regra_antiga_cujo_primeiro_campo_e_o_dono():
    from appgenesis.services.process_settings.additional_field_service import resolve_multiply_group_rule_key_v1

    rules = [{"key": "departamento_cargo", "mode": "multiply", "repeated_field_keys": KEYS[:2]}]
    assert resolve_multiply_group_rule_key_v1(rules, "custom_departamento") == "departamento_cargo"
    assert resolve_multiply_group_rule_key_v1(rules, "custom_funcao") == "mult_custom_funcao"
    rules.append({"key": "mult_custom_departamento", "mode": "multiply", "repeated_field_keys": KEYS[:1]})
    assert resolve_multiply_group_rule_key_v1(rules, "custom_departamento") == "mult_custom_departamento"


def test_gravar_grupo_atualiza_regra_antiga_sem_criar_mult():
    config = {
        "process_quantity_fields": [
            {"key": "departamento_cargo", "mode": "multiply", "repeated_field_keys": KEYS[:2]},
        ]
    }
    _sync_multiply_group_rule_v1(
        config, "custom_departamento", "Departamento", KEYS, True, "h", "", "", KEYS[2:], KEYS[:2]
    )
    rules = config["process_quantity_fields"]
    assert [rule["key"] for rule in rules] == ["departamento_cargo"]
    assert rules[0]["repeated_field_keys"] == KEYS
    assert rules[0]["read_only_fields"] == KEYS[2:]
    assert rules[0]["unique_fields"] == KEYS[:2]
