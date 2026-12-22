"""Home do líder: liderados, ausências, reuniões, pendências e configuração dos blocos."""

from __future__ import annotations

import pytest
from jinja2 import Environment, FileSystemLoader
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from appgenesis.models import EntityMember, User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership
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
    for table in (User.__table__, Department.__table__, EntityMember.__table__, EntityDepartmentMembership.__table__):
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
    [block] = lh.build_leader_home_v1(db, entity_id=1, user_id=101)["blocks"]
    assert block["total"] == 2
    assert block["missing"] == [{"name": "Bruno", "departments": "Crianças"}]


def test_home_mostra_blocos_do_lider_sem_sem_pendencias(db):
    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    html = env.get_template("partials/home_summary_card_v1.html").render(
        initial_menu="home", show_system_summary=False,
        leader_home=lh.build_leader_home_v1(db, entity_id=1, user_id=101),
    )
    assert "A minha equipa" in html and "Bruno" in html
    assert "Sem pendências." not in html
