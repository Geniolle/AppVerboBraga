"""Departamentos de uma pessoa (varios, cada um com cargo): regra de lider e isolamento por entidade."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntitySequence
from appgenesis.services import department_memberships as dm


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    for table in (Department.__table__, EntityDepartmentMembership.__table__, EntitySequence.__table__):
        table.create(engine)
    maker = sessionmaker(bind=engine)
    with maker() as session:
        session.add_all(
            [
                Department(id=1, entity_id=1, name="Crianças", is_active=True),
                Department(id=2, entity_id=1, name="Louvor", is_active=True),
                Department(id=3, entity_id=1, name="Diaconato", is_active=True),
                Department(id=4, entity_id=2, name="Louvor", is_active=True),
            ]
        )
        session.flush()
        yield session


def _seed_leader(db, *, entity_id=1, member=97, department=2):
    db.add(
        EntityDepartmentMembership(
            entity_id=entity_id, id=900 + member * 10 + department, entity_member_id=member,
            department_id=department, role_name=dm.LEADER_ROLE, is_active=True,
        )
    )
    db.flush()


def test_pessoa_com_tres_departamentos_e_lista_completa(db):
    for department in (1, 2, 3):
        _seed_leader(db, department=department)
    dm.replace_member_departments(
        db, entity_id=1, entity_member_id=98,
        pairs=[("Crianças", "Colaborador"), ("Louvor", "Colaborador"), ("Diaconato", "Coordenador")],
        actor_entity_member_id=97,
    )
    assert dm.list_member_departments(db, entity_id=1, entity_member_id=98) == [
        ("Crianças", "Colaborador"),
        ("Diaconato", "Coordenador"),
        ("Louvor", "Colaborador"),
    ]


def test_lider_altera_o_proprio_departamento(db):
    _seed_leader(db)
    dm.replace_member_departments(
        db, entity_id=1, entity_member_id=98, pairs=[("Louvor", "Colaborador")], actor_entity_member_id=97
    )
    assert dm.list_member_departments(db, entity_id=1, entity_member_id=98) == [("Louvor", "Colaborador")]


def test_sem_ser_lider_nao_altera(db):
    _seed_leader(db, department=2)
    with pytest.raises(PermissionError):
        dm.replace_member_departments(
            db, entity_id=1, entity_member_id=98, pairs=[("Crianças", "Colaborador")], actor_entity_member_id=97
        )
    with pytest.raises(PermissionError):
        dm.replace_member_departments(
            db, entity_id=1, entity_member_id=98, pairs=[("Crianças", "Colaborador")], actor_entity_member_id=None
        )
    assert dm.list_member_departments(db, entity_id=1, entity_member_id=98) == []


def test_lider_de_um_departamento_nao_mexe_noutro(db):
    _seed_leader(db, department=2)
    dm.replace_member_departments(
        db, entity_id=1, entity_member_id=98, pairs=[("Louvor", "Colaborador")], actor_entity_member_id=97
    )
    with pytest.raises(PermissionError):
        dm.replace_member_departments(
            db, entity_id=1, entity_member_id=98,
            pairs=[("Louvor", "Colaborador"), ("Crianças", "Colaborador")], actor_entity_member_id=97,
        )
    assert dm.list_member_departments(db, entity_id=1, entity_member_id=98) == [("Louvor", "Colaborador")]


def test_remover_desativa_e_readicionar_reativa_a_mesma_linha(db):
    _seed_leader(db)
    dm.replace_member_departments(
        db, entity_id=1, entity_member_id=98, pairs=[("Louvor", "Colaborador")], actor_entity_member_id=97
    )
    dm.replace_member_departments(db, entity_id=1, entity_member_id=98, pairs=[], actor_entity_member_id=97)
    assert dm.list_member_departments(db, entity_id=1, entity_member_id=98) == []
    dm.replace_member_departments(
        db, entity_id=1, entity_member_id=98, pairs=[("Louvor", "Colaborador")], actor_entity_member_id=97
    )
    rows = db.query(EntityDepartmentMembership).filter_by(entity_member_id=98).all()
    assert len(rows) == 1 and rows[0].is_active is True


def test_departamento_inexistente_recusado(db):
    _seed_leader(db)
    with pytest.raises(ValueError):
        dm.replace_member_departments(
            db, entity_id=1, entity_member_id=98, pairs=[("Inexistente", "Colaborador")], actor_entity_member_id=97
        )


def test_departamento_de_outra_entidade_nao_casa(db):
    # "Louvor" existe na entidade 2 (id 1), mas a entidade 1 usa o seu proprio (id 2).
    _seed_leader(db)
    dm.replace_member_departments(
        db, entity_id=1, entity_member_id=98, pairs=[("Louvor", "Colaborador")], actor_entity_member_id=97
    )
    rows = db.query(EntityDepartmentMembership).filter_by(entity_member_id=98).all()
    assert [(r.entity_id, r.department_id) for r in rows] == [(1, 2)]


def test_lideres_listados_por_entidade(db):
    _seed_leader(db, department=2)
    assert dm.led_department_ids(db, entity_id=1, entity_member_id=97) == {2}
    assert dm.led_department_ids(db, entity_id=2, entity_member_id=97) == set()
    assert dm.led_department_ids(db, entity_id=1, entity_member_id=None) == set()


def test_admin_sem_ser_lider_gere_qualquer_departamento(db):
    # Sem lider em Louvor: so o admin/owner consegue atribuir o primeiro lider.
    dm.replace_member_departments(
        db, entity_id=1, entity_member_id=98,
        pairs=[("Louvor", dm.LEADER_ROLE)],
        actor_entity_member_id=None,
        can_manage_all=True,
    )
    assert dm.list_member_departments(db, entity_id=1, entity_member_id=98) == [("Louvor", dm.LEADER_ROLE)]


def test_sem_lider_e_sem_admin_continua_bloqueado(db):
    with pytest.raises(PermissionError):
        dm.replace_member_departments(
            db, entity_id=1, entity_member_id=98,
            pairs=[("Louvor", dm.LEADER_ROLE)],
            actor_entity_member_id=None,
        )


def test_legado_gere_departamentos_sem_ser_lider():
    # Regra no handler: owner ou legado passam can_manage_all=True.
    from pathlib import Path

    src = Path("appgenesis/routes/profile/handlers/process_data.py").read_text(encoding="utf-8")
    body = src.split("def _can_manage_departments_v1", 1)[1].split("\ndef ", 1)[0]
    assert '"legado"' in body
    assert "is_admin_user" in body

def test_adam_additive_assignment_preserves_other_memberships(db):
    dm.replace_member_departments(db, entity_id=1, entity_member_id=98,
        pairs=[("Crianças", "Colaborador")], actor_entity_member_id=None, can_manage_all=True)
    dm.replace_member_departments(db, entity_id=1, entity_member_id=98,
        pairs=[("Louvor", "Colaborador")], actor_entity_member_id=None, can_manage_all=True,
        mode="add")
    assert dm.list_member_departments(db, entity_id=1, entity_member_id=98) == [
        ("Crianças", "Colaborador"), ("Louvor", "Colaborador")]
