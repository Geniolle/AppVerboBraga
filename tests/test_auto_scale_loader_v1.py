"""Escala automática: os dados vêm da configuração da app e a simulação nunca grava."""

from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from appgenesis.models import Entity, EntityMenuData, SidebarMenuSetting, User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services.auto_scale.engine import Need, Published, generate
from appgenesis.services.auto_scale.loader import ScaleConfigError, load_scale_input


def _script(name):
    # scripts/ nao esta no caminho do pytest: carrega-se pelo ficheiro.
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1] / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


slots_script, script = _script("menu_lugares_escala_v1"), _script("escala_automatica_v1")
DEPT, WHO, ROLE, ROOM, DAY = "c_dep", "c_pessoa", "c_funcao", "c_sala", "c_data"
START = date(2027, 1, 1)
MENUS = {"slots": "lugares_da_escala", "absences": "ausencias_x"}


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(*_args, **_kwargs):
    return "JSON"


def _list(key, source, **extra):
    return {"key": key, "label": key, "field_type": "list", "list_source_type": source, **extra}


SCALE = {
    "additional_fields": [
        _list(DEPT, "automatic_sessions", automatic_source_field_key="custom_departamentos"),
        _list(WHO, "department_members"), _list(ROLE, "department_roles"),
        _list(ROOM, "manual", manual_list_items=["Sala 1", "Sala 2"]),
        {"key": DAY, "label": "Data", "field_type": "date"},
    ],
    "single_slot_fields": [DEPT, ROLE, ROOM, DAY],
}
TEAM = {
    "additional_fields": [
        _list("t_dep", "automatic_sessions"), _list("t_cargo", "manual"),
        _list("t_vezes", "manual", manual_list_items=["1 vez ao mês", "2 vezes ao mês", "Quando for preciso"]),
        _list("t_funcao", "department_roles"),
        _list("t_dia", "manual", manual_list_items=["Domingo", "Quarta-feira"]),
        _list("t_semana", "manual", manual_list_items=["1.ª semana", "2.ª semana", "Última semana"]),
        {"key": "t_prio", "field_type": "number"},
    ],
    "process_quantity_fields": [{
        "key": "grupo", "repeated_field_keys": ["t_dep", "t_cargo", "t_vezes", "t_funcao", "t_dia", "t_semana", "t_prio"],
        "scale_fields": {"weekday": "t_dia", "preferred_week": "t_semana", "priority": "t_prio"},
    }],
}
ABSENCES = {"additional_fields": [{"key": "a_de", "field_type": "date"}, {"key": "a_ate", "field_type": "date"}]}
SHARE = "custom_acumular_no_mesmo_dia"
DEPARTMENTS = {
    "additional_fields": [{"key": "custom_departamentos", "label": "Departamentos", "field_type": "header"},
                          {"key": "d_funcao", "label": "Função", "field_type": "text"}],
    "process_quantity_fields": [{"key": "mult", "mode": "multiply", "header_key": "custom_departamentos",
                                 "repeated_field_keys": ["d_funcao"]}],
}


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    for model in (Entity, EntityMenuData, SidebarMenuSetting, Department, ProcessRecord, User, EntityMember,
                  EntityDepartmentMembership):
        model.__table__.create(engine)
    with Session(engine) as session:
        session.add(Entity(id=1, name="Entidade Teste"))
        session.add_all([Department(id=1, entity_id=1, name="Dep Um", is_active=True),
                         Department(id=2, entity_id=1, name="Dep Dois", is_active=True)])
        for key, config in (("escala_x", SCALE), ("equipa_x", TEAM), ("ausencias_x", ABSENCES), ("sessoes", DEPARTMENTS)):
            session.add(SidebarMenuSetting(entity_id=1, menu_key=key, menu_label=key, menu_config=json.dumps(config)))
        session.commit()
        slots_script.create_menus(session, scale_key="escala_x", team_key="equipa_x", entity_id=1)
        slots_script.create_sharing_field(session, entity_id=1)
        _person(session, 1, "Ana Um", availability="2 vezes ao mês", birth_date=date(1990, 1, 24),
                settings={"priority": 2, "extra": 1, "weekday": "Domingo", "preferred_week": "Última semana",
                          "every_month": True, "communion": True})
        _person(session, 2, "Bia Dois")
        _person(session, 3, "Caio Três", availability="Quando for preciso", settings={"priority": 1})
        _slot(session)
        session.commit()
        yield session


def _person(session, number, name, *, department=1, availability=None, settings=None, positions=("Alfa",),
            role="Colaborador", link=None, **extra):
    if session.get(EntityMember, (1, number)) is None:
        session.add(EntityMember(entity_id=1, id=number, full_name=name, legacy_member_id=number * 10, **extra))
        session.add(User(id=number * 100, member_id=number * 10, login_email=f"u{number}@x.pt", password_hash="x"))
    session.add(EntityDepartmentMembership(
        entity_id=1, id=number * 100 + department * 10 + (role != "Colaborador"), entity_member_id=number,
        department_id=department, role_name=role, is_active=True, positions=list(positions) or None,
        availability=availability, scale_settings=settings, scale_link_entity_member_id=link,
    ))
    session.flush()


def _record(session, menu, values, *, state="ativo", author=None):
    number = len(session.scalars(select(ProcessRecord.id)).all())
    session.add(ProcessRecord(entity_id=1, menu_key=menu, record_id=f"r{number}", state=state, section_key="",
                              values_json=json.dumps(values), created_by_user_id=author))
    session.flush()


def _slot(session, department="Dep Um", role="Alfa", day="Domingo", week="Todas", quantity="1", **extra):
    _record(session, MENUS["slots"], {DEPT: department, ROLE: role, "custom_dia_da_semana": day,
                                      "custom_semana_do_mes": week, "custom_quantidade": quantity, **extra})


def _roles(session, department, **options):
    """Função = opção de acumular, como o ecrã Departamentos as grava."""
    rows = [{"d_funcao": role, **({SHARE: option} if option else {})} for role, option in options.items()]
    session.get(Department, department).dynamic_values = json.dumps({"quantity__sessoes__mult": json.dumps(rows)})
    session.flush()


def _configure(session):
    return script.configure(session, scale_key="escala_x", team_key="equipa_x", menus=MENUS, entity_id=1)


def _load(session, **options):
    return load_scale_input(session, entity_id=1, menu_key="escala_x", department_id=1, start=START, **options)


def _people(session):
    return {person.id: person for person in _load(session).data.people}


def test_ligacao_reconhece_os_campos_e_so_acrescenta_a_sua_chave(db):
    config = _configure(db)
    assert config["scale"] == {"department": DEPT, "person": WHO, "role": ROLE, "date": DAY, "room": ROOM}
    assert config["availability"] == {"1 vez ao mês": 1, "2 vezes ao mês": 2}
    assert config["on_call"] == ["Quando for preciso"]
    assert config["weekdays"] == {"Domingo": 6, "Quarta-feira": 2}
    assert config["weeks"] == {"Todas": 0, "1.ª semana": 1, "2.ª semana": 2, "Última semana": 5}
    assert config["sharing"] == {"field": SHARE, "options": dict(zip(slots_script.SHARING_OPTIONS, ("none", "own", "any")))}
    stored = json.loads(db.scalar(select(SidebarMenuSetting.menu_config).where(SidebarMenuSetting.menu_key == "escala_x")))
    assert {key: value for key, value in stored.items() if key != "auto_scale"} == SCALE


def test_sem_ligacao_ou_sem_lugares_nao_gera(db):
    with pytest.raises(ScaleConfigError, match="não está configurada"):
        _load(db)
    _configure(db)
    with pytest.raises(ScaleConfigError, match="lugares"):
        load_scale_input(db, entity_id=1, menu_key="escala_x", department_id=2, start=START)
    with pytest.raises(ScaleConfigError, match="Departamento"):
        load_scale_input(db, entity_id=1, menu_key="escala_x", department_id=99, start=START)


def test_pessoa_junta_o_que_ela_diz_e_o_que_o_lider_define(db):
    _configure(db)
    ana, bia, caio = (_people(db)[number] for number in (1, 2, 3))
    assert (ana.monthly, ana.priority, ana.extra, ana.weekday, ana.preferred_week) == (2, 2, 1, 6, 5)
    assert ana.every_month and ana.communion and ana.birthday == (1, 24)
    assert (bia.monthly, bia.priority, bia.fills_gaps) == (1, None, False)
    assert (caio.monthly, caio.on_call, caio.fills_gaps) == (1, True, True)
    assert _load(db).missing_availability == (2,)


def test_dois_cargos_somam_funcoes_e_vale_a_disponibilidade_menor(db):
    _configure(db)
    _person(db, 1, "Ana Um", role="Líder", availability="1 vez ao mês", positions=("Beta",))
    assert (_people(db)[1].monthly, _people(db)[1].positions) == (1, frozenset({"Alfa", "Beta"}))


def test_ficam_de_fora_inativos_eliminados_e_sem_funcao(db):
    _configure(db)
    _person(db, 4, "Duda", profile_custom_fields={"contactos__estado": "inativo"})
    _person(db, 5, "Eva", positions=())
    _person(db, 6, "Fred", department=2)
    assert set(_people(db)) == {1, 2, 3}


def test_ausencias_sao_de_quem_as_criou_e_so_as_ativas(db):
    _configure(db)
    _record(db, "ausencias_x", {"a_de": "2027-01-02", "a_ate": "2027-01-05"}, author=200)
    _record(db, "ausencias_x", {"a_de": "2027-01-09"}, author=200)
    _record(db, "ausencias_x", {"a_de": "2027-01-20"}, author=200, state="inativo")
    assert _people(db)[2].absences == (
        (date(2027, 1, 2), date(2027, 1, 5)), (date(2027, 1, 9), date(2027, 1, 9)),
    )
    assert _people(db)[1].absences == ()


def test_lugares_so_do_departamento(db):
    _configure(db)
    _slot(db, role="Beta", day="Quarta-feira", week="Última semana", quantity="3", **{ROOM: "Sala 2"})
    _slot(db, department="Dep Dois", role="Outra")
    assert _load(db).data.needs == (Need("Alfa", 6, 1), Need("Beta", 2, 3, week=5, room="Sala 2"))


def test_acumular_vem_da_funcao_em_departamentos_e_por_marcar_nao_acumula(db):
    _configure(db)
    none, own, any_ = slots_script.SHARING_OPTIONS
    _slot(db, role="Beta")
    _slot(db, role="Gama")
    _slot(db, role="Delta")
    _roles(db, 1, Alfa=any_, Beta=own, Gama=none, Delta="")
    _roles(db, 2, Alfa=own, Outra=any_)
    for day, role in (("2027-01-10", "Alfa"), ("2027-01-17", "Outra"), ("2027-01-24", "Sem registo")):
        _record(db, "escala_x", {DEPT: "Dep Dois", WHO: "Ana Um", ROLE: role, DAY: day})
    data = _load(db).data
    assert (data.shares_own, data.shares_any) == ({"Alfa", "Beta"}, {"Alfa"})
    assert [(item.position, item.shares) for item in data.published] == [
        ("Alfa", False), ("Outra", True), ("Sem registo", False),
    ]


def test_opcao_de_acumular_desconhecida_nao_gera(db):
    _configure(db)
    _roles(db, 1, Alfa="Talvez")
    with pytest.raises(ScaleConfigError, match="Acumular"):
        _load(db)


def test_configurar_le_menu_partilhado_de_outra_entidade(db, monkeypatch):
    rows = script._menu_rows_for_entity(db, 1)
    monkeypatch.setattr(script, "_menu_rows_for_entity", lambda *_: rows)
    db.execute(update(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == "ausencias_x").values(entity_id=2))
    assert _configure(db)["absences"]["menu"] == "ausencias_x"


def test_escala_publicada_conta_e_os_inativos_nao(db):
    _configure(db)
    for day, department, name, state in (
        ("2027-01-03", "Dep Um", "bia  dois", "ativo"), ("2027-01-10", "Dep Um", "Quem Saiu", "ativo"),
        ("2027-01-17", "Dep Dois", "Ana Um", "ativo"), ("2027-01-24", "Dep Dois", "Quem Saiu", "ativo"),
        ("2027-01-31", "Dep Um", "Ana Um", "inativo"),
    ):
        _record(db, "escala_x", {DEPT: department, WHO: name, ROLE: "Alfa", DAY: day}, state=state)
    data = _load(db).data
    assert data.published == (
        Published(date(2027, 1, 3), "Alfa", 2), Published(date(2027, 1, 10), "Alfa", None),
        Published(date(2027, 1, 17), "Alfa", 1, own_department=False),
    )
    assert min(decision.slot.date for decision in generate(data).decisions) == date(2027, 1, 17)


def test_nomes_repetidos_ou_valor_desconhecido_param_com_mensagem(db):
    _configure(db)
    _person(db, 7, "ana um")
    with pytest.raises(ScaleConfigError, match="mesmo nome"):
        _load(db)
    db.rollback()
    _configure(db)
    db.execute(update(EntityDepartmentMembership).where(EntityDepartmentMembership.entity_member_id == 1)
               .values(availability="Às vezes"))
    with pytest.raises(ScaleConfigError, match="Às vezes"):
        _load(db)


def test_simulacao_mostra_pessoas_motivos_e_avisos_sem_gravar(db):
    _configure(db)
    db.commit()
    before = db.scalars(select(ProcessRecord.values_json)).all()
    lines = script.simulate(db, scale_key="escala_x", department="Dep Um", entity_id=1, start=START,
                            closed=[date(2027, 1, 10)])
    assert lines[0].startswith("Departamento: Dep Um. Lugares: ")
    assert "17/01/2027 | Alfa | Caio Três | É a sua vez na fila." in lines
    assert not any("10/01/2027" in line for line in lines)
    assert "Aviso: Bia Dois não indicou a disponibilidade." in lines
    assert not (db.new or db.dirty or db.deleted)
    assert db.scalars(select(ProcessRecord.values_json)).all() == before
