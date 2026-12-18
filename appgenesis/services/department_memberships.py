"""Departamentos de uma pessoa na entidade (varios, cada um com cargo).

Fonte unica: entity_department_memberships. Quem grava e o lider do departamento
(vinculo ativo com cargo LEADER_ROLE nesse departamento). O colaborador so le.
"""

from __future__ import annotations

from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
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


def list_department_member_options(session: Session, *, entity_id: int, exclude_member_id: Optional[int] = None) -> list[dict]:
    """Opcoes "Pessoas do mesmo departamento": 1 opcao por pessoa com linhas ativas (value = id, label = nome).
    departments = ids dos departamentos da pessoa, separados por virgula; o cliente filtra por linha."""
    rows = session.execute(
        select(
            EntityDepartmentMembership.entity_member_id,
            EntityDepartmentMembership.department_id,
            EntityMember.full_name,
        )
        .join(
            EntityMember,
            (EntityMember.entity_id == EntityDepartmentMembership.entity_id)
            & (EntityMember.id == EntityDepartmentMembership.entity_member_id),
        )
        .where(
            EntityDepartmentMembership.entity_id == int(entity_id),
            EntityDepartmentMembership.is_active.is_(True),
        )
        .order_by(EntityMember.full_name, EntityDepartmentMembership.entity_member_id)
    ).all()
    grouped: dict[int, dict] = {}
    for member_id, department_id, full_name in rows:
        if exclude_member_id is not None and int(member_id) == int(exclude_member_id):
            continue
        option = grouped.setdefault(
            int(member_id),
            {"value": str(int(member_id)), "label": str(full_name or ""), "status": "active", "departments": []},
        )
        option["departments"].append(str(int(department_id)))
    return [
        {**option, "departments": ",".join(option["departments"])}
        for option in grouped.values()
    ]


def list_member_department_rows(session: Session, *, entity_id: int, entity_member_id: int) -> list[dict]:
    """Linhas ativas da pessoa: departamento, cargo, disponibilidade e ligacao de escala (id do membro)."""
    rows = session.execute(
        select(
            EntityDepartmentMembership.id,
            Department.name,
            EntityDepartmentMembership.role_name,
            EntityDepartmentMembership.availability,
            EntityDepartmentMembership.scale_link_entity_member_id,
            EntityDepartmentMembership.department_id,
        )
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
        .order_by(Department.name, EntityDepartmentMembership.role_name, EntityDepartmentMembership.id)
    ).all()
    link_ids = {int(row.scale_link_entity_member_id) for row in rows if row.scale_link_entity_member_id}
    link_names = {}
    if link_ids:
        link_names = {
            int(mid): str(name)
            for mid, name in session.execute(
                select(EntityMember.id, EntityMember.full_name).where(
                    EntityMember.entity_id == int(entity_id), EntityMember.id.in_(link_ids)
                )
            ).all()
        }
    return [
        {
            "membership_id": int(row.id),
            "department_name": str(row.name),
            "role_name": str(row.role_name),
            "department_id": int(row.department_id),
            "availability": str(row.availability or ""),
            "scale_link_entity_member_id": int(row.scale_link_entity_member_id or 0),
            "scale_link_name": link_names.get(int(row.scale_link_entity_member_id or 0), ""),
        }
        for row in rows
    ]


def build_department_rule_items(
    session: Session,
    *,
    entity_id: int,
    entity_member_id: Optional[int],
    repeated_field_keys: list[str],
) -> list[dict]:
    """Itens de um grupo Multiplicar de leitura: 1 item por linha (departamento + cargo).
    Contrato de campos: 1.o = departamento, 2.o = cargo; 3.o (opcional) = disponibilidade; 4.o (opcional) = ligacao.
    Sem pessoa ou sem os 2 primeiros campos: vazio. Cada item traz membership_id para gravacao."""
    if entity_member_id is None or len(repeated_field_keys) < 2:
        return []
    department_field, role_field = repeated_field_keys[0], repeated_field_keys[1]
    availability_field = repeated_field_keys[2] if len(repeated_field_keys) > 2 else ""
    link_field = repeated_field_keys[3] if len(repeated_field_keys) > 3 else ""
    items: list[dict] = []
    for row in list_member_department_rows(session, entity_id=entity_id, entity_member_id=int(entity_member_id)):
        item = {
            "membership_id": str(row["membership_id"]),
            # Ids para o editor (ligacao grava o id do membro; filtro por departamento no cliente).
            "department_id": str(row["department_id"]),
            "scale_link_id": str(row["scale_link_entity_member_id"] or ""),
            department_field: row["department_name"],
            role_field: row["role_name"],
        }
        if availability_field:
            item[availability_field] = row["availability"]
        if link_field:
            item[link_field] = row["scale_link_name"]
        items.append(item)
    return items


def save_department_row_preferences(
    session: Session,
    *,
    entity_id: int,
    entity_member_id: int,
    rows: list[dict],
) -> None:
    """Grava disponibilidade e ligacao de escala das linhas da propria pessoa.
    Ligacao simetrica: A -> B grava tambem B -> A na linha do mesmo departamento (B tem de servir la).
    rows: [{"membership_id": int, "availability"?: str, "scale_link_entity_member_id"?: int | None}].
    So as chaves presentes sao gravadas (campos marcados so leitura nao entram)."""
    own_rows = {
        row["membership_id"]: row
        for row in list_member_department_rows(session, entity_id=entity_id, entity_member_id=entity_member_id)
    }
    for entry in rows:
        membership_id = int(entry.get("membership_id") or 0)
        if membership_id not in own_rows:
            raise PermissionError("Linha de departamento não pertence a esta pessoa.")
        membership = session.get(EntityDepartmentMembership, (int(entity_id), membership_id))
        department_id = own_rows[membership_id]["department_id"]
        if "availability" in entry:
            membership.availability = str(entry.get("availability") or "").strip() or None
        if "scale_link_entity_member_id" not in entry:
            continue
        link_id = int(entry.get("scale_link_entity_member_id") or 0) or None
        if link_id == int(entity_member_id):
            raise ValueError("Não pode ligar-se a si próprio.")
        previous_link = membership.scale_link_entity_member_id
        membership.scale_link_entity_member_id = link_id
        if previous_link and previous_link != link_id:
            _clear_reverse_link(session, entity_id, previous_link, department_id, entity_member_id)
        if link_id:
            target = session.scalar(
                select(EntityDepartmentMembership).where(
                    EntityDepartmentMembership.entity_id == int(entity_id),
                    EntityDepartmentMembership.entity_member_id == link_id,
                    EntityDepartmentMembership.department_id == department_id,
                    EntityDepartmentMembership.is_active.is_(True),
                ).limit(1)
            )
            if target is None:
                raise ValueError("A pessoa ligada tem de servir neste departamento.")
            target.scale_link_entity_member_id = int(entity_member_id)
    session.flush()


def _clear_reverse_link(session: Session, entity_id: int, other_member_id: int, department_id: int, me: int) -> None:
    other = session.scalar(
        select(EntityDepartmentMembership).where(
            EntityDepartmentMembership.entity_id == int(entity_id),
            EntityDepartmentMembership.entity_member_id == int(other_member_id),
            EntityDepartmentMembership.department_id == int(department_id),
            EntityDepartmentMembership.is_active.is_(True),
        ).limit(1)
    )
    if other is not None and other.scale_link_entity_member_id == int(me):
        other.scale_link_entity_member_id = None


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
    can_manage_all: bool = False,
    mode: str = "replace",
) -> None:
    """Grava os departamentos da pessoa (conjunto completo). So altera o que o ator lidera.

    can_manage_all: admin/owner do sistema gere qualquer departamento sem ser lider.
    mode: replace substitui o conjunto, add acrescenta e remove retira apenas os vínculos indicados.
    Raises PermissionError se mudar um departamento que o ator nao lidera.
    Raises ValueError se um departamento nao existe na entidade.
    """
    if mode not in {"replace","add","remove"}:
        raise ValueError("Modo de alteração de vínculo inválido.")
    by_name = _department_ids_by_name(session, entity_id)
    desired: set[tuple[int, str]] = set()
    for dept_name, role in pairs:
        clean_name = str(dept_name or "").strip().lower()
        clean_role = str(role or "").strip()
        if not clean_name or not clean_role:
            continue
        dept_id = by_name.get(clean_name)
        if dept_id is None:
            raise ValueError(f"Departamento inexistente: {dept_name}.")
        if (dept_id, clean_role) in desired:
            raise ValueError(
                f"{dept_name} — {clean_role} aparece em mais de uma linha. Cada departamento e cargo só pode existir uma vez."
            )
        desired.add((dept_id, clean_role))

    current_rows = session.scalars(
        select(EntityDepartmentMembership).where(
            EntityDepartmentMembership.entity_id == int(entity_id),
            EntityDepartmentMembership.entity_member_id == int(entity_member_id),
            EntityDepartmentMembership.is_active.is_(True),
        )
    ).all()
    current = {(int(row.department_id), row.role_name): row for row in current_rows}
    to_add = set() if mode == "remove" else desired - set(current)
    to_remove = set(current) - desired if mode == "replace" else set(current) & desired if mode == "remove" else set()
    affected = {dept_id for dept_id, _ in to_add | to_remove}
    if affected and not can_manage_all and not affected <= led_department_ids(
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
