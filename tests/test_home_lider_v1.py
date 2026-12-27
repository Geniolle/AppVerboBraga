"""Home do líder: liderados, ausências, reuniões, pendências e configuração dos blocos."""

from __future__ import annotations

import json
from datetime import date

import pytest
from jinja2 import Environment, FileSystemLoader
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from appgenesis.models import EntityMember, SidebarMenuSetting, User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services import leader_home as lh


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(*_args, **_kwargs):
    return "JSON"


def _person(db, key, name, *, entity_id=1, **extra):
    db.add(EntityMember(entity_id=entity_id, id=key, full_name=name, legacy_member_id=key * 10 + entity_id, **extra))
    db.add(User(id=key * 100 + entity_id, member_id=key * 10 + entity_id, login_email=f"u{key}.{entity_id}@x.pt",
                password_hash="x"))


def _link(db, person, department, *, role="Colaborador", entity_id=1, active=True, availability=None):
    db.add(EntityDepartmentMembership(
        entity_id=entity_id, id=person * 100 + department, entity_member_id=person, department_id=department,
        role_name=role, is_active=active, availability=availability,
    ))


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    for table in (User.__table__, Department.__table__, EntityMember.__table__, EntityDepartmentMembership.__table__,
                  ProcessRecord.__table__, SidebarMenuSetting.__table__):
        table.create(engine)
    with sessionmaker(bind=engine)() as session:
        session.add_all([
            Department(id=1, entity_id=1, name="Crianças", is_active=True),
            Department(id=2, entity_id=1, name="Louvor", is_active=True),
            Department(id=3, entity_id=1, name="Diaconato", is_active=True),
            Department(id=4, entity_id=2, name="Outra", is_active=True),
        ])
        _person(session, 1, "Lia Líder")
        _person(session, 2, "Ana")
        _person(session, 3, "Bruno")
        _person(session, 4, "Caio de outro departamento")
        _person(session, 5, "Duda ex-membro")
        _person(session, 6, "Eva inativa", profile_custom_fields={"contactos__estado": "inativo"})
        _person(session, 7, "Outra entidade", entity_id=2)
        _link(session, 1, 1, role="Líder")
        _link(session, 1, 2, role="Líder")
        _link(session, 2, 1, availability="Domingos")
        _link(session, 2, 2, availability="Domingos")
        _link(session, 3, 1)
        _link(session, 4, 3)
        _link(session, 5, 1, active=False)
        _link(session, 6, 1)
        _link(session, 7, 4, entity_id=2)
        session.flush()
        yield session


def test_liderados_so_dos_departamentos_que_lidera(db):
    team = lh.load_leader_team_v1(db, entity_id=1, user_id=101)
    assert team["departments"] == ["Crianças", "Louvor"]
    assert [p["name"] for p in team["people"]] == ["Ana", "Bruno"]
    assert [p["user_id"] for p in team["people"]] == [201, 301]


def test_quem_nao_lidera_nao_tem_blocos(db):
    assert lh.build_leader_home_v1(db, entity_id=1, user_id=201) is None
    assert lh.build_leader_home_v1(db, entity_id=2, user_id=101) is None
    assert lh.build_leader_home_v1(db, entity_id=None, user_id=101) is None


def test_equipa_conta_pessoas_e_lista_quem_nao_tem_disponibilidade(db):
    block = _block(lh.build_leader_home_v1(db, entity_id=1, user_id=101), "equipa")
    assert block["total"] == 2
    assert block["missing"] == [{"name": "Bruno", "departments": "Crianças"}]


def test_home_mostra_blocos_do_lider_sem_sem_pendencias(db):
    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    env.globals["sidebar_icon_custom_svg"] = lambda *_: ""
    html = env.get_template("partials/home_summary_card_v1.html").render(
        initial_menu="home", show_system_summary=False,
        leader_home=lh.build_leader_home_v1(db, entity_id=1, user_id=101),
    )
    assert "A minha equipa" in html and "Bruno" in html
    assert "Sem pendências." not in html


TODAY = date(2026, 12, 22)


def _block(home, key):
    return next(block for block in home["blocks"] if block["key"] == key)


def _absence(db, record_id, author, start, end="", *, entity_id=1, state="ativo"):
    db.add(ProcessRecord(
        entity_id=entity_id, menu_key="ausencias", record_id=record_id, state=state, created_by_user_id=author,
        values_json=json.dumps({"custom_data_inicio": start, "custom_data_fim": end,
                                "custom_titulo": "Motivo privado"}),
    ))
    db.flush()


ABSENCE_MENU = [{"key": "ausencias", "process_field_options": [
    {"key": "custom_data_inicio", "field_type": "date"}, {"key": "custom_data_fim", "field_type": "date"}]}]


def test_ausencias_dos_liderados_so_com_nome_e_periodo(db):
    _absence(db, "em_curso", 201, "2026-12-20", "2026-12-23")
    _absence(db, "um_dia", 301, "2027-01-05")
    _absence(db, "passada", 201, "2026-12-01", "2026-12-02")
    _absence(db, "longe", 201, "2027-02-01")
    _absence(db, "inativa", 201, "2026-12-24", state="inativo")
    _absence(db, "outro_departamento", 401, "2026-12-24")
    _absence(db, "outra_entidade", 201, "2026-12-24", entity_id=2)
    home = lh.build_leader_home_v1(db, entity_id=1, user_id=101, today=TODAY, sidebar_menu_settings=ABSENCE_MENU)
    absences = _block(home, "a_seguir")["absences"]
    assert [(a["name"], a["period"]) for a in absences] == [("Ana", "20/12 a 23/12"), ("Bruno", "05/01")]
    assert "Motivo privado" not in str(home)


def _event(title, day, target="", state="ativo"):
    return {"state": state, "values": {"custom_titulo_da_agenda": title, "custom_data_do_agendamento": day,
                                       "custom_departamento_alvo": target}}


def test_agenda_mostra_todos_os_departamentos_que_o_perfil_deixa_ver(db):
    records = [_event("Reunião Louvor", "2026-12-23", "Louvor"), _event("Culto", "2026-12-27"),
               _event("Reunião alheia", "2026-12-23", "Diaconato"), _event("Longe", "2027-03-01"),
               _event("Cancelado", "2026-12-23", state="inativo")]
    records += [_event(f"Extra {n}", "2026-12-30") for n in range(6)]
    for record in records:
        record["values"]["custom_tipo_de_agendamento"] = "reuniao"
    kwargs = {"entity_id": 1, "user_id": 101, "today": TODAY, "history_map": {"agenda": records}}
    home = lh.build_leader_home_v1(db, visible_menu_keys=["agenda"], **kwargs)
    events = _block(home, "reunioes")["events"]
    assert [(e["title"], e["department"]) for e in events][:3] == [
        ("Reunião Louvor", "Louvor"), ("Reunião alheia", "Diaconato"), ("Culto", ""),
    ]
    assert len(events) == 9
    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    env.globals["sidebar_icon_custom_svg"] = lambda *_: ""
    html = env.get_template("partials/home_leader_blocks_v1.html").render(leader_home=home)
    assert "Reunião alheia · Diaconato" in html and "Ver mais (6)" in html
    assert _block(lh.build_leader_home_v1(db, **kwargs), "reunioes")["events"] == []


PENDING_MENU = [{"key": "app_reporte", "label": "Reporte Infantil", "menu_config": {"pending_rule": {
    "field_key": "custom_incidente", "value": "Sim", "done_field_key": "custom_status", "done_value": "Concluído"}}}]


def _report(db, record_id, author, *, status="", entity_id=1):
    db.add(ProcessRecord(
        entity_id=entity_id, menu_key="app_reporte", record_id=record_id, state="ativo", created_by_user_id=author,
        values_json=json.dumps({"custom_incidente": "1", "custom_status": status, "custom_nota": "Dado de criança"}),
    ))
    db.flush()


@pytest.mark.parametrize("title, label", [("", "Reporte Infantil"), ("Assunto X", "Assunto X")])
def test_o_assunto_da_pendencia_vem_da_regra(db, title, label):
    _report(db, "a", 201)
    rule = {**PENDING_MENU[0]["menu_config"]["pending_rule"], "title": title}
    home = lh.build_leader_home_v1(db, entity_id=1, user_id=101, today=TODAY, visible_menu_keys=["app_reporte"],
                                   sidebar_menu_settings=[{**PENDING_MENU[0], "menu_config": {"pending_rule": rule}}])
    assert [r["label"] for r in _block(home, "pendencias")["rows"]] == [label]


@pytest.mark.parametrize("can_open", [True, False])
def test_pendencias_so_dos_liderados_e_abre_o_que_o_perfil_mostra(db, can_open):
    history = {"app_reporte": [{"record_id": "a"}] if can_open else []}
    _report(db, "a", 201)
    _report(db, "resolvida", 201, status="Concluído")
    _report(db, "alheia", 401)
    _report(db, "outra_entidade", 201, entity_id=2)
    home = lh.build_leader_home_v1(db, entity_id=1, user_id=101, today=TODAY,
                                   visible_menu_keys=["app_reporte"], sidebar_menu_settings=PENDING_MENU,
                                   history_map=history)
    rows = _block(home, "pendencias")["rows"]
    assert [(r["record_id"], r["name"], r["can_open"]) for r in rows] == [("a", "Ana", can_open)]
    assert "Dado de criança" not in str(home)
    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    env.globals["sidebar_icon_custom_svg"] = lambda *_: ""
    html = env.get_template("partials/home_leader_blocks_v1.html").render(leader_home=home)
    assert ("open_record=a" in html) is can_open
    hidden = lh.build_leader_home_v1(db, entity_id=1, user_id=101, sidebar_menu_settings=PENDING_MENU)
    assert _block(hidden, "pendencias")["rows"] == []


def test_blocos_ligar_titulo_e_ordem(db):
    assert [b["key"] for b in lh.normalize_leader_blocks_v1(None)] == ["pendencias", "presencas", "trocas", "a_seguir", "reunioes", "equipa"]
    db.add(SidebarMenuSetting(entity_id=1, menu_key="home", menu_label="Home", menu_config='{"outra": 1}'))
    db.flush()
    ok, error = lh.update_leader_blocks_v1(db, [
        {"key": "pendencias", "title": "", "order": "3", "enabled": False},
        {"key": "a_seguir", "title": "Próximos", "order": "2", "enabled": True},
        {"key": "equipa", "title": "Equipa", "order": "1", "enabled": True},
        {"key": "inventado", "title": "X", "order": "1", "enabled": True},
    ])
    assert (ok, error) == (True, "")
    config = json.loads(db.query(SidebarMenuSetting).one().menu_config)
    assert config["outra"] == 1
    home = lh.build_leader_home_v1(db, entity_id=1, user_id=101,
                                   sidebar_menu_settings=[{"key": "home", "menu_config": config}])
    assert [(b["key"], b["title"]) for b in home["blocks"]] == [("equipa", "Equipa"), ("a_seguir", "Próximos"), ("reunioes", "Reuniões 14+")]
    off = [{**b, "enabled": False} for b in config["leader_blocks"]]
    assert lh.build_leader_home_v1(db, entity_id=1, user_id=101, sidebar_menu_settings=[
        {"key": "home", "menu_config": {"leader_blocks": off}}]) is None


@pytest.mark.parametrize("allowed", [True, False])
def test_rota_grava_os_blocos_so_com_permissao(monkeypatch, allowed):
    from contextlib import nullcontext
    from appgenesis.routes.profile.process_settings import subsequent_field_handlers as routes

    saved = []
    monkeypatch.setattr(routes, "open_settings_session_v1", lambda *_: nullcontext(object()))
    monkeypatch.setattr(routes, "get_current_user", lambda *a: {"id": 1})
    monkeypatch.setattr(routes, "get_session_entity_id", lambda *a: 1)
    monkeypatch.setattr(routes, "can_act_on_menu_v1", lambda *a, **k: allowed)
    monkeypatch.setattr(routes, "update_leader_blocks_v1", lambda session, rows: saved.extend(rows) or (True, ""))
    handler = routes.edit_sidebar_menu_leader_blocks_handler
    response = getattr(handler, "__wrapped__", handler)(
        request=object(), menu_key="home", block_key=["equipa", "a_seguir"], block_title=["E", "A"],
        block_order=["1", "2"], block_enabled=["equipa"], redirect_menu="administrativo",
        redirect_target="#settings-menu-edit-card", return_url="",
    )
    assert response.status_code == 303
    assert [(r["key"], r["enabled"]) for r in saved] == ([("equipa", True), ("a_seguir", False)] if allowed else [])


def test_card_do_processo_nao_repete_o_que_o_bloco_do_lider_mostra():
    blocks = [{"menu_key": "app_reporte", "rows": [{"record_id": "a"}, {"record_id": "b"}]}]
    home = {"blocks": [{"key": "pendencias", "rows": [{"menu_key": "app_reporte", "record_id": "a"}]}]}
    assert lh.dedupe_pending_blocks_v1(blocks, home) == [{"menu_key": "app_reporte", "rows": [{"record_id": "b"}]}]
    assert lh.dedupe_pending_blocks_v1(blocks, None) == blocks
    assert len(blocks[0]["rows"]) == 2


def test_sem_campos_de_data_nao_diz_que_ninguem_esta_ausente(db):
    home = lh.build_leader_home_v1(db, entity_id=1, user_id=101, today=TODAY)
    assert _block(home, "a_seguir")["absences"] is None
