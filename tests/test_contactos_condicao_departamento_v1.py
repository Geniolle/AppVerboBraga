"""Contactos: a Condicao "Registos do departamento da funcao" filtra as pessoas pelos departamentos do utilizador.

Sem esse filtro, quem tem a funcao de Colaborador da Crianças via todas as pessoas da entidade.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.models import Base, Entity, EntityMember
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from appgenesis.services import process_records_service
from appgenesis.services.contactos_view import list_contactos
from appgenesis.services.department_record_scope import DEPARTMENT_RECORD_SCOPE_V1


@pytest.fixture()
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        db.add(Entity(id=1, name="Um"))
        db.add_all([Department(id=1, entity_id=1, name="Crianças"), Department(id=2, entity_id=1, name="Louvor")])
        db.add_all([
            EntityMember(entity_id=1, id=1, full_name="Ana", email="ana@x.pt"),
            EntityMember(entity_id=1, id=2, full_name="Rui", email="rui@x.pt"),
            EntityMember(entity_id=1, id=3, full_name="Sem dept", email="sem@x.pt"),
        ])
        db.flush()
        db.add_all([
            EntityDepartmentMembership(entity_id=1, id=1, entity_member_id=1, department_id=1, role_name="Colaborador", is_active=True),
            EntityDepartmentMembership(entity_id=1, id=2, entity_member_id=2, department_id=2, role_name="Colaborador", is_active=True),
        ])
        db.commit()
        yield db
    engine.dispose()


def test_sem_filtro_lista_todas_as_pessoas(session):
    names = {row["values"]["custom_nome"] for row in list_contactos(session, entity_id=1)}
    assert names == {"Ana", "Rui", "Sem dept"}


def test_com_filtro_so_pessoas_do_departamento(session):
    rows = list_contactos(session, entity_id=1, department_names=frozenset({"crianças"}))
    assert [row["values"]["custom_nome"] for row in rows] == ["Ana"]


def test_com_filtro_sem_departamento_nao_aparece(session):
    rows = list_contactos(session, entity_id=1, department_names=frozenset({"crianças", "louvor"}))
    assert sorted(row["values"]["custom_nome"] for row in rows) == ["Ana", "Rui"]


def test_servico_aplica_condicao_do_departamento_ao_viewer(session, monkeypatch):
    from appgenesis.services import access_filter

    monkeypatch.setattr(access_filter, "record_scope_for_menu_v1", lambda *a, **k: DEPARTMENT_RECORD_SCOPE_V1)
    monkeypatch.setattr(access_filter, "department_scope_v1", lambda *a, **k: (frozenset({"crianças"}), False))
    rows = process_records_service.list_process_records(
        session, entity_id=1, menu_key="membresia", viewer_user_id=7
    )
    assert [row["values"]["custom_nome"] for row in rows] == ["Ana"]


def test_servico_sem_condicao_departamento_mostra_todos(session, monkeypatch):
    from appgenesis.services import access_filter

    monkeypatch.setattr(access_filter, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    rows = process_records_service.list_process_records(
        session, entity_id=1, menu_key="membresia", viewer_user_id=7
    )
    assert len(rows) == 3
