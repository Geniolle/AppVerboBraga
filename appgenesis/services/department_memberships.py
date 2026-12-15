"""Departamentos de uma pessoa na entidade (varios, cada um com cargo).

Fonte unica: entity_department_memberships. Quem grava e o lider do departamento
(vinculo ativo com cargo LEADER_ROLE nesse departamento). O colaborador so le.
"""

from __future__ import annotations

from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from appgenesis.services.entity_scoped_sync import next_entity_id

LEADER_ROLE = "Líder"

# Valor de rule["read_only_source"] (Configuração dos campos > Multiplicar > Só leitura):
# o grupo Multiplicar de Meus dados mostra os departamentos da pessoa, sem edição.
READ_ONLY_SOURCE_CONTACTOS_DEPARTAMENTOS = "contactos_departamentos"


def list_member_departments(session: Session, *, entity_id: int, entity_member_id: int) -> list[tuple[str, str]]:
    """Pares (departamento, cargo) ativos da pessoa, por nome de departamento."""
    rows = session.execute(
        select(Department.name, EntityDepartmentMembership.role_name)
        .join(
            Department,
            (Department.entity_id == EntityDepartmentMembership.entity_id)
            & (Department.id == EntityDepartmentMembership.department_id),
        )
        .where(
            EntityDepartmentMembership.entity_id == int(entity_id),
            EntityDepartmentMembership.entity_member_id == int(entity_member_id),
            EntityDepartmentMembership.is_active.is_(True),
        )
        .order_by(Department.name, EntityDepartmentMembership.role_name)
    ).all()
    return [(str(name), str(role)) for name, role in rows]


def build_department_rule_items(
    session: Session,
    *,
    entity_id: int,
    entity_member_id: Optional[int],
    repeated_field_keys: list[str],
) -> list[dict[str, str]]:
    """Itens de um grupo Multiplicar de leitura: 1 item por departamento.
    Contrato: 1.º campo do grupo = departamento, 2.º = cargo. Sem pessoa ou sem grupo de 2 campos: vazio."""
    if entity_member_id is None or len(repeated_field_keys) != 2:
        return []
    department_field, role_field = repeated_field_keys
    return [
        {department_field: dept, role_field: role}
        for dept, role in list_member_departments(
            session, entity_id=int(entity_id), entity_member_id=int(entity_member_id)
        )
    ]


def led_department_ids(session: Session, *, entity_id: int, entity_member_id: Optional[int]) -> set[int]:
    if entity_member_id is None:
        return set()
    rows = session.scalars(
        select(EntityDepartmentMembership.department_id).where(
            EntityDepartmentMembership.entity_id == int(entity_id),
            EntityDepartmentMembership.entity_member_id == int(entity_member_id),
            EntityDepartmentMembership.role_name == LEADER_ROLE,
            EntityDepartmentMembership.is_active.is_(True),
        )
    ).all()
    return {int(row) for row in rows}


def _department_ids_by_name(session: Session, entity_id: int) -> dict[str, int]:
    rows = session.execute(
        select(Department.id, Department.name).where(Department.entity_id == int(entity_id))
    ).all()
    return {str(name).strip().lower(): int(dept_id) for dept_id, name in rows}


def replace_member_departments(
    session: Session,
    *,
    entity_id: int,
    entity_member_id: int,
    pairs: Iterable[tuple[str, str]],
    actor_entity_member_id: Optional[int],
) -> None:
    """Grava os departamentos da pessoa (conjunto completo). So altera o que o ator lidera.

    Raises PermissionError se mudar um departamento que o ator nao lidera.
    Raises ValueError se um departamento nao existe na entidade.
    """
    by_name = _department_ids_by_name(session, entity_id)
    desired: set[tuple[int, str]] = set()
    for dept_name, role in pairs:
        clean_name = str(dept_name or "").strip().lower()
        clean_role = str(role or "").strip()
        if not clean_name or not clean_role:
            continue
        dept_id = by_name.get(clean_name)
        if dept_id is None:
            raise ValueError(f"departamento inexistente: {dept_name}")
        desired.add((dept_id, clean_role))

    current_rows = session.scalars(
        select(EntityDepartmentMembership).where(
            EntityDepartmentMembership.entity_id == int(entity_id),
            EntityDepartmentMembership.entity_member_id == int(entity_member_id),
            EntityDepartmentMembership.is_active.is_(True),
        )
    ).all()
    current = {(int(row.department_id), row.role_name): row for row in current_rows}
    to_add = desired - set(current)
    to_remove = set(current) - desired
    affected = {dept_id for dept_id, _ in to_add | to_remove}
    if affected and not affected <= led_department_ids(
        session, entity_id=entity_id, entity_member_id=actor_entity_member_id
    ):
        raise PermissionError("so o lider do departamento pode alterar os departamentos da pessoa")

    for key in to_remove:
        current[key].is_active = False
    for dept_id, role in to_add:
        existing = session.scalar(
            select(EntityDepartmentMembership).where(
                EntityDepartmentMembership.entity_id == int(entity_id),
                EntityDepartmentMembership.entity_member_id == int(entity_member_id),
                EntityDepartmentMembership.department_id == dept_id,
                EntityDepartmentMembership.role_name == role,
            )
        )
        if existing is not None:
            existing.is_active = True
            continue
        session.add(
            EntityDepartmentMembership(
                entity_id=int(entity_id),
                id=next_entity_id(session, int(entity_id), "entity_department_memberships"),
                entity_member_id=int(entity_member_id),
                department_id=dept_id,
                role_name=role,
                is_active=True,
            )
        )
    session.flush()


__all__ = [
    "LEADER_ROLE",
    "led_department_ids",
    "list_member_departments",
    "replace_member_departments",
]
