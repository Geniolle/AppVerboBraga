"""Equipa: o líder vê só os seus liderados e atribui-lhes a função no departamento."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from appgenesis.models import SidebarMenuSetting, User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services import equipa_view as ev
from appgenesis.services import process_records_service as records

# scripts/ nao esta no caminho do pytest: carrega-se pelo ficheiro.
_spec = importlib.util.spec_from_file_location(
    "menu_equipa_v1", Path(__file__).resolve().parents[1] / "scripts" / "menu_equipa_v1.py"
)
_script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_script)
team_config, without_positions = _script.team_config, _script.without_positions

DEPT, ROLE, FUNCS = "custom_departamento", "custom_funcao", "custom_funcao_no_departamento"
RULE_KEY = "departamento_cargo"
STORAGE = "quantity__sessoes__mult_custom_cargo"
COLABORADOR = {
    "sidebar_section": "igreja",
    "additional_fields": [
        {"key": "custom_membresia_bp", "label": "Contactos", "field_type": "header"},
        {"key": "custom_nome", "label": "Nome", "field_type": "text"},
        {"key": "custom_telefone", "label": "Telefone", "field_type": "phone"},
        {"key": "custom_morada", "label": "Morada", "field_type": "text"},
        {"key": DEPT, "label": "Departamento", "field_type": "list", "list_source_type": "automatic_sessions"},
        {"key": ROLE, "label": "Cargo", "field_type": "list", "list_source_type": "manual"},
        {"key": "custom_disponibilidade_mensal", "label": "Disponibilidade", "field_type": "list"},
        {"key": FUNCS, "label": "Função no departamento", "field_type": "list", "list_source_type": "department_roles"},
    ],
    "visible_fields": ["custom_nome", DEPT, ROLE, FUNCS],
    "process_visible_field_rows": [{"field_key": key, "header_key": "custom_membresia_bp"} for key in (DEPT, FUNCS)],
    "process_quantity_fields": [{
        "key": RULE_KEY, "mode": "multiply", "max_items": 10, "header_key": "custom_membresia_bp",
        "unique_fields": [DEPT, ROLE], "read_only_fields": ["custom_disponibilidade_mensal"],
        "repeated_field_keys": [DEPT, ROLE, "custom_disponibilidade_mensal", FUNCS],
    }],
}
CONFIG = team_config(COLABORADOR, {})
LIDER, OUTRO_LIDER, ADMIN = 101, 901, 801


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(*_args, **_kwargs):
    return "JSON"


def _roles(*names):
    return json.dumps({STORAGE: json.dumps([{"custom_cargo": name} for name in names])})


@pytest.fixture()
def db(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    for model in (User, Department, EntityMember, EntityDepartmentMembership, SidebarMenuSetting):
        model.__table__.create(engine)
    monkeypatch.setattr("appgenesis.menu_settings._active_owner_entity_id", lambda session: None)
    sessoes = {"process_quantity_fields": [{
        "key": "mult_custom_cargo", "header_key": "custom_departamentos", "repeated_field_keys": ["custom_cargo"],
    }]}

    def person(key, name, entity_id=1, **extra):
        session.add(EntityMember(entity_id=entity_id, id=key, full_name=name, primary_phone=f"91{key}",
                                 legacy_member_id=key * 10 + entity_id, **extra))
        session.add(User(id=key * 100 + entity_id, member_id=key * 10 + entity_id,
                         login_email=f"u{key}.{entity_id}@x.pt", password_hash="x"))

    def link(person_id, department, role="Colaborador", entity_id=1, active=True, positions=None):
        session.add(EntityDepartmentMembership(
            entity_id=entity_id, id=person_id * 100 + department, entity_member_id=person_id,
            department_id=department, role_name=role, is_active=active, positions=positions,
        ))

    with sessionmaker(bind=engine)() as session:
        session.add_all([
            Department(id=1, entity_id=1, name="Crianças", is_active=True, dynamic_values=_roles("Professor(a)", "Monitor(a)")),
            Department(id=2, entity_id=1, name="Louvor", is_active=True, dynamic_values=_roles("Bateria", "Baixo")),
            Department(id=3, entity_id=1, name="Diaconato", is_active=True, dynamic_values=_roles("Ceia")),
            Department(id=4, entity_id=2, name="Crianças", is_active=True),
            SidebarMenuSetting(entity_id=1, menu_key="sessoes", menu_label="Definições", menu_config=json.dumps(sessoes)),
            SidebarMenuSetting(entity_id=1, menu_key="equipa", menu_label="Equipa", menu_config=json.dumps(CONFIG)),
        ])
        person(1, "Lia Líder")
        person(2, "Ana", profile_custom_fields={"custom_morada": "Rua privada"})
        person(3, "Bruno")
        person(4, "Caio")
        person(5, "Duda saiu")
        person(6, "Eva inativa", profile_custom_fields={"contactos__estado": "inativo"})
        person(7, "Outra entidade", entity_id=2)
        person(8, "Admin sem equipa")
        person(9, "Otto Líder")
        link(1, 1, "Líder")
        link(1, 2, "Líder")
        link(2, 1, positions=["Professor(a)"])
        link(2, 2)
        link(2, 3, positions=["Ceia"])
        link(3, 1)
        link(4, 3)
        link(5, 1, active=False)
        link(6, 1)
        link(7, 4, entity_id=2)
        link(9, 3, "Líder")
        session.flush()
        yield session


def _names(db, user_id, entity_id=1):
    return [r["values"]["custom_nome"] for r in ev.list_team(db, entity_id=entity_id, viewer_user_id=user_id)]


def _positions(db, person_id, department):
    return db.get(EntityDepartmentMembership, (1, person_id * 100 + department)).positions


def _save(db, user_id, record_id, *rows):
    payload = json.dumps([dict(zip((DEPT, ROLE, FUNCS), row)) for row in rows])
    return ev.update_team_member(db, entity_id=1, viewer_user_id=user_id, record_id=record_id, payload=payload)


# ###################################################################################
# (1) QUEM APARECE
# ###################################################################################
def test_lider_ve_so_os_seus_uma_vez_e_sem_ele_proprio(db):
    assert _names(db, LIDER) == ["Ana", "Bruno"]
    assert _names(db, OUTRO_LIDER) == ["Ana", "Caio"]


def test_quem_nao_lidera_nao_ve_ninguem_mesmo_administrador(db):
    assert _names(db, ADMIN) == _names(db, 201) == _names(db, None) == []
    assert _names(db, LIDER, entity_id=2) == []


def test_pessoa_mostra_so_os_departamentos_liderados_e_os_campos_do_menu(db):
    ana = ev.get_team_member(db, entity_id=1, viewer_user_id=LIDER, record_id="p2")
    assert json.loads(ana["values"][RULE_KEY]) == [
        {DEPT: "Crianças", ROLE: "Colaborador", FUNCS: "Professor(a)"},
        {DEPT: "Louvor", ROLE: "Colaborador", FUNCS: ""},
    ]
    assert ana["values"][DEPT] == "Crianças — Colaborador — Professor(a), Louvor — Colaborador"
    assert set(ana["values"]) == {"custom_nome", "custom_telefone", DEPT, RULE_KEY}


def test_servico_de_registos_exige_quem_ve_e_nao_cria(db):
    assert "equipa" in records.ENTITY_RECORD_MENU_KEYS
    assert records.list_process_records(db, entity_id=1, menu_key="equipa") == []
    assert len(records.list_process_records(db, entity_id=1, menu_key="equipa", viewer_user_id=LIDER)) == 2
    assert records.list_process_records(db, entity_id=1, menu_key="equipa", viewer_user_id=LIDER, state="inativo") == []
    assert records.get_process_record(db, entity_id=1, menu_key="equipa", record_id="p2") is None
    with pytest.raises(ValueError):
        records.create_process_record(db, entity_id=1, menu_key="equipa", values={"custom_nome": "Nova"})


# ###################################################################################
# (2) GRAVAR
# ###################################################################################
def test_lider_da_varias_funcoes_e_os_outros_departamentos_ficam(db):
    assert _save(db, LIDER, "p2", ("Crianças", "Colaborador", "Professor(a) · Monitor(a)"), ("Louvor", "Colaborador", "Baixo"))
    assert _positions(db, 2, 1) == ["Professor(a)", "Monitor(a)"]
    assert _positions(db, 2, 2) == ["Baixo"]
    assert _positions(db, 2, 3) == ["Ceia"]


def test_lider_nao_grava_fora_da_sua_equipa(db):
    # Caio é só do Diaconato; Lia, Eva e a pessoa de outra entidade também não são da equipa.
    for record_id in ("p4", "p1", "p6", "p7", "p5", "", "x"):
        assert not _save(db, LIDER, record_id, ("Diaconato", "Colaborador", "Ceia"))
    assert not _save(db, ADMIN, "p2", ("Crianças", "Colaborador", ""))
    # Ana é da equipa, mas Lia não lidera o Diaconato.
    with pytest.raises(PermissionError):
        _save(db, LIDER, "p2", ("Diaconato", "Colaborador", ""))
    assert _positions(db, 2, 3) == ["Ceia"]


def test_funcao_de_outro_departamento_e_recusada_e_linha_sem_campo_nao_muda(db):
    with pytest.raises(ValueError, match="não existe nos cargos do departamento Crianças"):
        _save(db, LIDER, "p2", ("Crianças", "Colaborador", "Bateria"))
    assert _save(db, LIDER, "p2", ("Crianças", "Colaborador"))
    assert _positions(db, 2, 1) == ["Professor(a)"]


def test_gravar_nao_cria_nem_tira_vinculos(db):
    before = db.query(EntityDepartmentMembership).filter_by(is_active=True).count()
    assert _save(db, LIDER, "p3", ("Louvor", "Colaborador", "Baixo"))
    assert _save(db, LIDER, "p3")
    assert db.query(EntityDepartmentMembership).filter_by(is_active=True).count() == before


# ###################################################################################
# (3) ROTA E PERFIL
# ###################################################################################
def _post(monkeypatch, db, *, levels=None, action="update", record_id="p2", funcs="Monitor(a)", user_id=LIDER):
    monkeypatch.setattr(process_data, "object_field_levels_v1", lambda *a, **k: levels)
    monkeypatch.setattr(process_data, "_build_post_save_redirect_url_v6", lambda form, **params: json.dumps(params))
    row = {DEPT: "Crianças", ROLE: "Colaborador", FUNCS: funcs}
    response = process_data._save_entity_process_record(
        session=db, submitted_form={f"process_quantity_payload__{RULE_KEY}": json.dumps([row])},
        process_setting={"process_quantity_fields": CONFIG["process_quantity_fields"],
                         "process_additional_fields": CONFIG["additional_fields"]},
        menu_key="equipa", section_key="custom_equipa", section_field_keys=["custom_nome"],
        history_action=action, record_id=record_id, entity_id=1, user_id=user_id,
    )
    return SimpleNamespace(text=str(response.headers["location"]))


def test_rota_grava_so_com_o_perfil_a_deixar_alterar(db, monkeypatch):
    assert "profile_error" in _post(monkeypatch, db, levels={FUNCS: False}).text
    assert "profile_error" in _post(monkeypatch, db, levels={DEPT: True}).text
    assert _positions(db, 2, 1) == ["Professor(a)"]
    assert "profile_success" in _post(monkeypatch, db, levels={FUNCS: True}).text
    assert _positions(db, 2, 1) == ["Monitor(a)"]


def test_rota_recusa_criar_eliminar_inativar_e_pessoas_de_fora(db, monkeypatch):
    for action in ("create", "delete", "toggle_status", ""):
        assert "profile_error" in _post(monkeypatch, db, action=action).text
    assert "profile_error" in _post(monkeypatch, db, record_id="p4").text
    assert "profile_error" in _post(monkeypatch, db, user_id=OUTRO_LIDER).text
    assert _positions(db, 2, 1) == ["Professor(a)"]


def test_formulario_so_deixa_editar_a_funcao():
    def setting():
        return {"key": "equipa", "process_additional_fields": CONFIG["additional_fields"],
                "process_quantity_fields": CONFIG["process_quantity_fields"]}

    row = setting()
    ev.mark_equipa_readonly_fields(row)
    readonly = {item["key"] for item in row["process_additional_fields"] if item.get("object_readonly")}
    assert readonly == {"custom_nome", "custom_telefone"}
    assert row["hide_inactive_records"]
    assert row["process_quantity_fields"][0]["read_only_fields"] == [DEPT, ROLE]
    row = setting()
    ev.mark_equipa_readonly_fields(row, {FUNCS: False})
    assert row["process_quantity_fields"][0]["read_only_fields"] == [DEPT, ROLE, FUNCS]
    # Perfil com Departamento e Cargo "só ver": continuam trancados, sem bloquear o bloco da função.
    for levels, locked in (({DEPT: False, ROLE: False, FUNCS: True}, [DEPT, ROLE]),
                           ({DEPT: False, ROLE: False, FUNCS: False}, [DEPT, ROLE, FUNCS])):
        row = setting()
        row["process_additional_fields"] = [
            {**item, "object_readonly": True} if levels.get(item["key"]) is False else item
            for item in row["process_additional_fields"]
        ]
        ev.mark_equipa_readonly_fields(row, levels)
        readonly = {item["key"] for item in row["process_additional_fields"] if item.get("object_readonly")}
        assert readonly == {"custom_nome", "custom_telefone"}
        assert row["process_quantity_fields"][0]["read_only_fields"] == locked
    other = {**setting(), "key": "membresia"}
    ev.mark_equipa_readonly_fields(other)
    assert not any(item.get("object_readonly") for item in other["process_additional_fields"])
    assert "hide_inactive_records" not in other


def test_guardar_aparece_quando_so_a_funcao_se_edita_e_as_linhas_sao_fixas():
    lists_js = Path("static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    body = lists_js.split("function hasEditableProcessFieldV1(", 1)[1].split("\nfunction ", 1)[0]
    assert "[data-multi-trigger]" in body
    quantity_js = Path("static/js/new_user/05_dynamic_process_quantity.js").read_text(encoding="utf-8")
    assert "(rule.readOnlyFields || []).includes(rule.repeatedFieldKeys[0])" in quantity_js
    assert quantity_js.count("!isLinkedRule && !fixedRowsV1") == 2
    nav_js = Path("static/js/new_user/07_navigation.js").read_text(encoding="utf-8")
    assert 'normalizeMenuKey(activeMenuKey) === "equipa"' in nav_js


# ###################################################################################
# (4) CONFIGURAÇÃO
# ###################################################################################
def test_retirar_do_colaborador_mantem_departamento_e_cargo():
    after = without_positions(COLABORADOR)
    assert FUNCS not in json.dumps(after)
    assert after["process_quantity_fields"][0]["repeated_field_keys"] == [DEPT, ROLE, "custom_disponibilidade_mensal"]
    assert FUNCS in json.dumps(COLABORADOR)
