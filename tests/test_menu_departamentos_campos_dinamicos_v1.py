from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.admin_subprocesses.registry import DEPARTAMENTOS_ADMIN_CONFIG, MENU_CONFIG
from appgenesis.admin_subprocesses.repositories.departments_repository import DepartmentsAdminRepository
from appgenesis.menu_settings import create_sidebar_menu_setting
from appgenesis.models import Base, Entity, SidebarMenuSetting
from appgenesis.models.department import Department, DepartmentMembership


def test_menu_and_departments_configs_use_dynamic_fields_from_their_headers():
    assert MENU_CONFIG.uses_dynamic_fields is True
    assert MENU_CONFIG.dynamic_fields_menu_key == "sessoes"
    assert MENU_CONFIG.dynamic_fields_section_header_key == "custom_menu"
    assert DEPARTAMENTOS_ADMIN_CONFIG.uses_dynamic_fields is True
    assert DEPARTAMENTOS_ADMIN_CONFIG.dynamic_fields_menu_key == "sessoes"
    assert DEPARTAMENTOS_ADMIN_CONFIG.dynamic_fields_section_header_key == "custom_departamentos"


@pytest.fixture()
def dept_session():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Department.__table__.create(engine)
    DepartmentMembership.__table__.create(engine)
    with sessionmaker(bind=engine)() as db:
        yield db


def _dept_repo() -> DepartmentsAdminRepository:
    return DepartmentsAdminRepository(DEPARTAMENTOS_ADMIN_CONFIG)


def test_department_dynamic_base_fields_map_to_columns(dept_session):
    ok, reason, key = _dept_repo().save_row(
        dept_session,
        {"dynamic_values": {"custom_nome_do_departamento": "Louvor", "custom_descricao": "Ministerio"}},
        context={"entity_id": 1},
    )
    dept_session.commit()
    assert (ok, reason) == (True, "saved")
    row = _dept_repo().get_for_edit(dept_session, key, {"entity_id": 1})
    assert row["label"] == "Louvor"
    assert row["description"] == "Ministerio"
    assert row["values"]["custom_nome_do_departamento"] == "Louvor"
    assert row["values"]["custom_descricao"] == "Ministerio"
    assert dept_session.execute(select(Department.dynamic_values)).scalar_one() is None


def test_department_extra_dynamic_fields_persist_as_json(dept_session):
    ok, _reason, key = _dept_repo().save_row(
        dept_session,
        {
            "label": "Diaconato",
            "status": "ativo",
            "dynamic_values": {"custom_nome_do_departamento": "Diaconato", "custom_responsavel": "Ana"},
        },
        context={"entity_id": 1},
    )
    dept_session.commit()
    assert ok is True
    stored = dept_session.execute(select(Department.dynamic_values)).scalar_one()
    assert json.loads(stored) == {"custom_responsavel": "Ana"}
    row = _dept_repo().get_for_edit(dept_session, key, {"entity_id": 1})
    assert row["values"]["custom_responsavel"] == "Ana"


def test_department_fixed_label_wins_over_dynamic_when_both_sent(dept_session):
    _dept_repo().save_row(
        dept_session,
        {"label": "Fixo", "dynamic_values": {"custom_nome_do_departamento": "Dinamico"}},
        context={"entity_id": 1},
    )
    dept_session.commit()
    assert dept_session.execute(select(Department.name)).scalar_one() == "Fixo"


def test_department_dynamic_label_required(dept_session):
    ok, reason, _ = _dept_repo().save_row(
        dept_session, {"dynamic_values": {"custom_descricao": "x"}}, context={"entity_id": 1}
    )
    assert (ok, reason) == (False, "label_required")


@pytest.fixture()
def menu_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[Entity.__table__, SidebarMenuSetting.__table__])
    maker = sessionmaker(bind=engine, future=True)
    session = maker()
    session.add(Entity(id=1, name="Entidade Teste"))
    session.commit()
    yield session
    session.close()


def test_menu_dynamic_label_creates_menu_and_stores_extra_values(menu_session):
    ok, error, menu_key = create_sidebar_menu_setting(
        menu_session,
        1,
        "",
        "all",
        dynamic_values={"custom_nome_no_menu_lateral": "Tesouraria", "custom_extra": "abc"},
    )
    menu_session.commit()
    assert ok is True, error
    row = menu_session.execute(
        select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == menu_key)
    ).scalar_one()
    assert row.menu_label == "Tesouraria"
    config = json.loads(row.menu_config)
    assert config["dynamic_values"] == {"custom_nome_no_menu_lateral": "Tesouraria", "custom_extra": "abc"}


def test_menu_fixed_label_still_works_without_dynamic_values(menu_session):
    ok, _error, menu_key = create_sidebar_menu_setting(menu_session, 1, "Processo Simples")
    menu_session.commit()
    assert ok is True
    row = menu_session.execute(
        select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == menu_key)
    ).scalar_one()
    assert "dynamic_values" not in json.loads(row.menu_config)


def test_fixed_name_fields_removed_from_forms():
    from appgenesis.admin_subprocesses.registry import DEPARTAMENTOS_ADMIN_CONFIG, MENU_CONFIG, SESSOES_CONFIG

    assert "label" not in {f.key for f in SESSOES_CONFIG.fields}
    assert "menu_label" not in {f.key for f in MENU_CONFIG.fields}
    assert {f.key for f in DEPARTAMENTOS_ADMIN_CONFIG.fields} == set()


def test_department_estado_custom_field_maps_to_status(dept_session):
    ok, _reason, key = _dept_repo().save_row(
        dept_session,
        {"dynamic_values": {"custom_nome_do_departamento": "Coral", "custom_estado": "Inativo"}},
        context={"entity_id": 1},
    )
    dept_session.commit()
    assert (ok, _reason) == (True, "saved")
    row = _dept_repo().get_for_edit(dept_session, key, {"entity_id": 1})
    assert row["status"] == "inativo"
    assert row["values"]["custom_estado"] == "Inativo"
    assert dept_session.execute(select(Department.dynamic_values)).scalar_one() is None


def test_department_edit_without_estado_keeps_current_status(dept_session):
    ok, _reason, key = _dept_repo().save_row(
        dept_session,
        {"dynamic_values": {"custom_nome_do_departamento": "Coral", "custom_estado": "Inativo"}},
        context={"entity_id": 1},
    )
    dept_session.commit()
    _dept_repo().save_row(
        dept_session,
        {"dynamic_values": {"custom_nome_do_departamento": "Coral 2"}},
        context={"entity_id": 1},
        edit_key=key,
    )
    dept_session.commit()
    row = _dept_repo().get_for_edit(dept_session, key, {"entity_id": 1})
    assert row["label"] == "Coral 2"
    assert row["status"] == "inativo"
