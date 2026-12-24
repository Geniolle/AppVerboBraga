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
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember, EntitySequence
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services import process_record_save
from appgenesis.services import equipa_view as ev
from appgenesis.services import process_records_service as records
from appgenesis.services.department_memberships import replace_member_departments
from appgenesis.services.process_settings.additional_field_service import _sync_multiply_group_rule_v1
from appgenesis.services.process_settings.quantity_field_service import normalize_menu_process_quantity_fields

# scripts/ nao esta no caminho do pytest: carrega-se pelo ficheiro.
_spec = importlib.util.spec_from_file_location(
    "menu_equipa_v1", Path(__file__).resolve().parents[1] / "scripts" / "menu_equipa_v1.py"
)
_script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_script)
team_config, without_positions, with_scale = _script.team_config, _script.without_positions, _script.with_scale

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
        "key": RULE_KEY, "label": "Departamento", "mode": "multiply", "max_items": 10, "header_key": "custom_membresia_bp",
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
    for model in (User, Department, EntityMember, EntityDepartmentMembership, EntitySequence, SidebarMenuSetting):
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
    monkeypatch.setattr(process_record_save, "object_field_levels_v1", lambda *a, **k: levels)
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


# ###################################################################################
# (5) CONFIGURAÇÃO DA ESCALA
# ###################################################################################
AVAIL = "custom_disponibilidade_mensal"
PRIO, EXTRA, DAY, WEEK, MONTHLY, CEIA = (key for _, key, *_ in _script.SCALE_FIELDS)
SCALE_CONFIG = with_scale(CONFIG, without_positions(COLABORADOR), ["Domingo", "Quarta-feira"])


@pytest.fixture()
def scale_db(db):
    menu = db.query(SidebarMenuSetting).filter_by(menu_key="equipa").one()
    menu.menu_config = json.dumps(SCALE_CONFIG)
    db.get(EntityDepartmentMembership, (1, 201)).availability = "2 vezes ao mês"
    db.flush()
    return db


def _scale(db, person_id, department):
    return db.get(EntityDepartmentMembership, (1, person_id * 100 + department)).scale_settings


def _save_scale(db, values, *, user_id=LIDER, record_id="p2", department="Crianças", role="Colaborador", **kwargs):
    payload = json.dumps([{DEPT: department, ROLE: role, **values}])
    return ev.update_team_member(
        db, entity_id=1, viewer_user_id=user_id, record_id=record_id, payload=payload, **kwargs
    )


def test_escala_grava_mostra_e_vazio_retira(scale_db):
    values = {PRIO: "2", EXTRA: "1", DAY: "Domingo", WEEK: "", MONTHLY: "1", CEIA: "0"}
    assert _save_scale(scale_db, values)
    assert _scale(scale_db, 2, 1) == {"priority": 2, "extra": 1, "weekday": "Domingo", "every_month": True}
    assert _positions(scale_db, 2, 1) == ["Professor(a)"]
    assert _scale(scale_db, 2, 2) is None and _scale(scale_db, 2, 3) is None
    ana = ev.get_team_member(scale_db, entity_id=1, viewer_user_id=LIDER, record_id="p2")
    row = json.loads(ana["values"][RULE_KEY])[0]
    assert (row[AVAIL], row[PRIO], row[EXTRA], row[MONTHLY], row[CEIA], row[WEEK]) == (
        "2 vezes ao mês", "2", "1", "1", "", "")
    assert _save_scale(scale_db, {PRIO: ""})
    assert _scale(scale_db, 2, 1) == {"extra": 1, "weekday": "Domingo", "every_month": True}
    assert _save_scale(scale_db, {EXTRA: "", DAY: "", MONTHLY: "0"})
    assert _scale(scale_db, 2, 1) is None


def test_escala_recusa_valores_invalidos_sem_gravar_nada(scale_db):
    for values in ({PRIO: "-1"}, {PRIO: "1.5"}, {EXTRA: "100"}, {EXTRA: "muito"}, {DAY: "Sexta"}, {WEEK: "9.ª semana"}):
        with pytest.raises(ValueError):
            _save_scale(scale_db, {**values, FUNCS: "Monitor(a)"})
    assert _scale(scale_db, 2, 1) is None and _positions(scale_db, 2, 1) == ["Professor(a)"]


def test_lider_nao_altera_a_disponibilidade_nem_outros_departamentos(scale_db):
    assert _save_scale(scale_db, {AVAIL: "4 vezes ao mês", PRIO: "1"})
    assert scale_db.get(EntityDepartmentMembership, (1, 201)).availability == "2 vezes ao mês"
    with pytest.raises(PermissionError):
        _save_scale(scale_db, {PRIO: "1"}, department="Diaconato")
    assert not _save_scale(scale_db, {PRIO: "1"}, record_id="p4", department="Diaconato")
    assert not _save_scale(scale_db, {PRIO: "1"}, user_id=ADMIN)
    assert _scale(scale_db, 2, 3) is None and _scale(scale_db, 4, 3) is None


def test_lider_aparece_para_se_configurar_e_nao_muda_o_cargo(scale_db):
    assert _names(scale_db, LIDER) == ["Ana", "Bruno", "Lia Líder"]
    assert _save_scale(scale_db, {PRIO: "3", FUNCS: "Monitor(a)"}, record_id="p1", role="Líder")
    mine = scale_db.get(EntityDepartmentMembership, (1, 101))
    assert (mine.role_name, mine.positions, mine.scale_settings) == ("Líder", ["Monitor(a)"], {"priority": 3})


def test_dois_cargos_no_departamento_ficam_com_a_mesma_configuracao(scale_db):
    scale_db.add(EntityDepartmentMembership(
        entity_id=1, id=299, entity_member_id=2, department_id=1, role_name="Coordenador", is_active=True))
    scale_db.flush()
    payload = json.dumps([{DEPT: "Crianças", ROLE: "Colaborador", PRIO: "5"}, {DEPT: "Crianças", ROLE: "Coordenador", PRIO: ""}])
    assert ev.update_team_member(scale_db, entity_id=1, viewer_user_id=LIDER, record_id="p2", payload=payload)
    assert _scale(scale_db, 2, 1) == {"priority": 5}
    assert scale_db.get(EntityDepartmentMembership, (1, 299)).scale_settings == {"priority": 5}


def test_perfil_decide_cada_campo_da_escala(scale_db):
    rules = normalize_menu_process_quantity_fields(SCALE_CONFIG["process_quantity_fields"])
    fields = SCALE_CONFIG["additional_fields"]
    assert ev.editable_fields(rules, fields, None) == {FUNCS, PRIO, EXTRA, DAY, WEEK, MONTHLY, CEIA}
    only = ev.editable_fields(rules, fields, {PRIO: True, EXTRA: False, AVAIL: True})
    assert only == {PRIO}
    assert _save_scale(scale_db, {PRIO: "1", EXTRA: "9", FUNCS: "Monitor(a)"}, editable=only)
    assert _scale(scale_db, 2, 1) == {"priority": 1} and _positions(scale_db, 2, 1) == ["Professor(a)"]


def test_formulario_tranca_a_disponibilidade_e_retira_campos_escondidos():
    def setting(hidden=()):
        shown = [field for field in SCALE_CONFIG["additional_fields"] if field["key"] not in hidden]
        return {"key": "equipa", "process_additional_fields": shown,
                "_objeto_full": {"process_additional_fields": SCALE_CONFIG["additional_fields"]},
                "process_quantity_fields": normalize_menu_process_quantity_fields(SCALE_CONFIG["process_quantity_fields"])}

    row = setting()
    ev.mark_equipa_readonly_fields(row)
    rule = row["process_quantity_fields"][0]
    assert rule["read_only_fields"] == [DEPT, ROLE, AVAIL]
    assert rule["repeated_field_keys"] == [DEPT, ROLE, AVAIL, FUNCS, PRIO, EXTRA, DAY, WEEK, MONTHLY, CEIA]
    assert rule["row_group_key"] == _script.SCALE_GROUP
    row = setting(hidden=(PRIO, AVAIL))
    ev.mark_equipa_readonly_fields(row, {FUNCS: True, EXTRA: True})
    rule = row["process_quantity_fields"][0]
    assert not {PRIO, AVAIL} & {*rule["repeated_field_keys"], *rule["read_only_fields"]}
    assert {DAY, WEEK, MONTHLY, CEIA} <= set(rule["read_only_fields"]) and EXTRA not in rule["read_only_fields"]


def test_gravar_a_configuracao_dos_campos_mantem_as_opcoes_da_escala():
    config = json.loads(json.dumps(SCALE_CONFIG))
    keys = [key for key in config["process_quantity_fields"][0]["repeated_field_keys"] if key != WEEK]
    _sync_multiply_group_rule_v1(config, DEPT, "Departamento", keys, True, "custom_equipa", read_only_fields=[DEPT, ROLE])
    rule = config["process_quantity_fields"][0]
    assert rule["row_group_key"] == _script.SCALE_GROUP
    assert rule["scale_fields"] == {
        "priority": PRIO, "extra": EXTRA, "weekday": DAY, "every_month": MONTHLY, "communion": CEIA}
    plain = normalize_menu_process_quantity_fields(CONFIG["process_quantity_fields"])[0]
    assert not {"scale_fields", "row_group_key"} & set(plain)
    with pytest.raises(SystemExit):
        with_scale(SCALE_CONFIG, COLABORADOR, ["Domingo"])


# ###################################################################################
# (6) MUDAR O CARGO NÃO PERDE OS DADOS DA PESSOA
# ###################################################################################
def _replace(db, *pairs, person_id=2, **kwargs):
    replace_member_departments(
        db, entity_id=1, entity_member_id=person_id, pairs=pairs, actor_entity_member_id=None, can_manage_all=True, **kwargs)
    return {
        (row.department_id, row.role_name): row
        for row in db.query(EntityDepartmentMembership).filter_by(entity_id=1, entity_member_id=person_id, is_active=True)
    }


def _data(row):
    return row.availability, row.scale_link_entity_member_id, row.positions, row.scale_settings


def test_mudar_o_cargo_mantem_disponibilidade_ligacao_funcao_e_escala(scale_db):
    row = scale_db.get(EntityDepartmentMembership, (1, 201))
    row.scale_link_entity_member_id, row.scale_settings = 3, {"priority": 4}
    before = _data(row)
    others = [("Louvor", "Colaborador"), ("Diaconato", "Colaborador")]
    active = _replace(scale_db, ("Crianças", "Coordenador"), *others)
    assert (1, "Colaborador") not in active and _data(active[(1, "Coordenador")]) == before
    # Voltar ao cargo antigo traz os dados atuais, não os da linha antiga.
    active[(1, "Coordenador")].scale_settings = {"priority": 9}
    active = _replace(scale_db, ("Crianças", "Colaborador"), *others)
    assert _data(active[(1, "Colaborador")]) == (*before[:3], {"priority": 9})


def test_sair_do_departamento_limpa_e_outro_departamento_nao_herda(scale_db):
    scale_db.get(EntityDepartmentMembership, (1, 201)).scale_settings = {"priority": 4}
    active = _replace(scale_db, ("Louvor", "Colaborador"), ("Louvor", "Coordenador"), ("Diaconato", "Colaborador"))
    assert _data(active[(2, "Coordenador")]) == (None, None, None, None)
    active = _replace(scale_db, ("Crianças", "Colaborador"), mode="add")
    assert active[(1, "Colaborador")].positions is None and active[(1, "Colaborador")].scale_settings is None
