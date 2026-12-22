"""O Adam nunca revela nomes fora do alcance de quem pergunta, nem em sugestões.

Base de dados real em memória, com duas entidades e nomes iguais.
"""
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.domains.adam import context, diagnostics, dialogue
from appgenesis.models import Base, Entity, EntityMember, EntityUser, Member, MemberEntity, User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership

SETTINGS = {"enabled": True, "execution": True}

# (entidade, pessoa, nome, [(departamento, cargo)])
PEOPLE = (
    (10, 1, "Lia Líder", [(1, "Líder")]),
    (10, 2, "Ana Dentro", [(1, "Colaborador")]),
    (10, 3, "Ana Fora", [(2, "Líder")]),
    (10, 4, "Rui Fora", [(2, "Colaborador")]),
    (20, 1, "Ana Dentro", [(3, "Líder")]),
    (20, 2, "Zita Alheia", [(3, "Colaborador")]),
)


@pytest.fixture
def church():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([Entity(id=10, entity_number=1001, name="Igreja A"), Entity(id=20, entity_number=1002, name="Igreja B")])
        session.add_all([Department(id=1, entity_id=10, name="Crianças", is_active=True),
                         Department(id=2, entity_id=10, name="Louvor", is_active=True),
                         Department(id=3, entity_id=20, name="Crianças", is_active=True)])
        session.flush()
        for entity_id, number, name, links in PEOPLE:
            legacy = entity_id * 10 + number
            email = f"p{legacy}@example.invalid"
            session.add(Member(id=legacy, full_name=name, primary_phone=str(900000000 + legacy), email=email))
            session.flush()
            session.add_all([User(id=legacy, member_id=legacy, login_email=email, password_hash="x", account_status="active"),
                             MemberEntity(member_id=legacy, entity_id=entity_id, status="active"),
                             EntityMember(entity_id=entity_id, id=number, full_name=name, legacy_member_id=legacy,
                                          is_collaborator=True, profile_custom_fields={})])
            session.flush()
            session.add(EntityUser(entity_id=entity_id, id=number, member_id=number, login_email=email,
                                   account_status="active", is_active=True))
            session.add_all([EntityDepartmentMembership(entity_id=entity_id, id=legacy * 10 + index, entity_member_id=number,
                                                        department_id=department, role_name=role, is_active=True)
                             for index, (department, role) in enumerate(links)])
            session.flush()
        session.commit()

        def person(entity_id, number, admin=False, visible=("administrativo", "sessoes", "membresia", "reporte")):
            legacy = entity_id * 10 + number
            dialogue.clear(entity_id, legacy)
            return context.Context(legacy, entity_id, f"p{legacy}@example.invalid", set(visible), admin, False, dict(SETTINGS))

        yield SimpleNamespace(db=session, person=person)
    engine.dispose()


REPORT = {"key": "reporte", "label": "Reporte", "config": {}}


def _ask_access(church, ctx, user, monkeypatch):
    monkeypatch.setattr(diagnostics, "menu_rows", lambda *a: [REPORT])
    monkeypatch.setattr(diagnostics, "functions", lambda *a: [])
    monkeypatch.setattr(diagnostics, "profiles", lambda *a: [])
    monkeypatch.setattr(diagnostics, "resolve_visible_menu_keys_v1", lambda *a: {"reporte"})
    monkeypatch.setattr(diagnostics, "resolve_menu_actions_v1", lambda *a, **k: frozenset({"exibir"}))
    monkeypatch.setattr(diagnostics, "hidden_tab_keys_v1", lambda *a, **k: frozenset())
    return diagnostics.diagnose(church.db, ctx, "authorization.diagnose", {"user": user, "menu": "reporte"})


def test_partial_name_never_suggests_people_outside_the_led_teams(church, monkeypatch):
    response = _ask_access(church, church.person(10, 1), "a", monkeypatch)
    text = str(response)
    assert "Ana Dentro" in text
    assert "Fora" not in text and "Alheia" not in text


def test_person_outside_scope_and_unknown_person_get_the_same_answer(church, monkeypatch):
    leader = church.person(10, 1)
    unknown = _ask_access(church, leader, "Pessoa Inexistente", monkeypatch)
    for query in ("Rui Fora", "#4", "p104@example.invalid", "Zita Alheia"):
        assert _ask_access(church, leader, query, monkeypatch) == unknown


def test_admin_sees_the_whole_entity_but_never_another(church, monkeypatch):
    admin = church.person(10, 1, admin=True)
    assert "Rui Fora" in str(_ask_access(church, admin, "Rui", monkeypatch))
    assert "Alheia" not in str(_ask_access(church, admin, "Zita", monkeypatch))
    assert _ask_access(church, admin, "Ana", monkeypatch)["options"] == ["Ana Dentro (#2)", "Ana Fora (#3)"]


def test_authorization_list_uses_the_official_actions_resolver(church, monkeypatch):
    """Sem substituir resolve_menu_actions_map_v1: a chamada tem de respeitar a assinatura oficial."""
    monkeypatch.setattr(diagnostics, "menu_rows", lambda *a: [REPORT])
    monkeypatch.setattr(diagnostics, "functions", lambda *a: [])
    monkeypatch.setattr(diagnostics, "resolve_visible_menu_keys_v1", lambda *a: {"reporte"})
    response = diagnostics.diagnose(church.db, church.person(10, 1, admin=True), "authorization.list", {"user": "#4"})
    assert response["state"] == "VALIDADO"
    assert [item["menu"] for item in response["evidence"][-1]["menus"]] == ["Reporte"]
