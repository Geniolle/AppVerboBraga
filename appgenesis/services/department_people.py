"""Pessoas e cargos do departamento num registo (docs/specs/pessoas-do-departamento-v1.md).

Campo de lista com a fonte "Pessoas do mesmo departamento" ou "Cargos do departamento" num processo
com registos partilhados: oferece o que pertence ao departamento escolhido no mesmo registo. Sem nomes
de menu nem de campo: tudo se reconhece pela fonte da lista.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.services.contactos_view import STATE_STORAGE_KEY
from appgenesis.services.department_memberships import DEPARTMENT_ROLES_LIST_SOURCE, list_department_roles
from appgenesis.services.department_record_scope import department_field_keys_v1
from appgenesis.services.support_account import is_support_account_email

DEPARTMENT_MEMBERS_LIST_SOURCE = "department_members"


def _key(value: Any) -> str:
    return str(value or "").strip().lower()


def _names(raw: Any) -> set[str]:
    return {name.strip().casefold() for name in str(raw or "").split(",") if name.strip()}


def _is_record_list(field: Any, process_setting: Any, source: str) -> bool:
    """Lista com esta fonte fora de um grupo Multiplicar (dentro dele valem as regras do grupo)."""
    if not isinstance(field, dict) or _key(field.get("list_source_type")) != source:
        return False
    rules = (process_setting if isinstance(process_setting, dict) else {}).get("process_quantity_fields") or []
    return _key(field.get("key")) not in {
        _key(key) for rule in rules if isinstance(rule, dict) for key in rule.get("repeated_field_keys") or []
    }


def is_record_people_field_v1(field: Any, process_setting: Any) -> bool:
    return _is_record_list(field, process_setting, DEPARTMENT_MEMBERS_LIST_SOURCE)


def is_record_role_field_v1(field: Any, process_setting: Any) -> bool:
    return _is_record_list(field, process_setting, DEPARTMENT_ROLES_LIST_SOURCE)


def list_department_people_options(
    session: Session, *, entity_id: int, departments: Iterable[str] | None = None
) -> list[dict[str, str]]:
    """Uma opcao por nome; "departments" = departamentos ativos da pessoa. O valor gravado e o nome, como nas outras listas.

    departments (casefold): so estes departamentos saem do servidor. Fora: eliminados, inativos em Contactos e suporte.
    """
    link = EntityDepartmentMembership
    rows = session.execute(
        select(EntityMember, Department.name)
        .join(link, (link.entity_id == EntityMember.entity_id) & (link.entity_member_id == EntityMember.id))
        .join(Department, (Department.entity_id == link.entity_id) & (Department.id == link.department_id))
        .where(
            link.entity_id == int(entity_id),
            link.is_active.is_(True),
            Department.is_active.is_(True),
            EntityMember.deleted_at.is_(None),
        )
        .order_by(EntityMember.full_name, EntityMember.id, Department.name)
    ).all()
    allowed = None if departments is None else set(departments)
    grouped: dict[str, list[str]] = {}
    for member, department in rows:
        name, department_name = str(member.full_name or "").strip(), str(department or "").strip()
        if not name or is_support_account_email(member.email):
            continue
        if str((member.profile_custom_fields or {}).get(STATE_STORAGE_KEY) or "") == "inativo":
            continue
        if allowed is not None and department_name.casefold() not in allowed:
            continue
        found = grouped.setdefault(name, [])
        if department_name not in found:
            found.append(department_name)
    return [
        {"value": name, "label": name, "status": "active", "departments": ",".join(found)}
        for name, found in grouped.items()
    ]


def list_department_role_options(
    session: Session, *, entity_id: int, departments: Iterable[str] | None = None
) -> list[dict[str, str]]:
    """Uma opcao por cargo registado em Definicoes > Departamentos; "departments" = departamentos que o tem."""
    allowed = None if departments is None else set(departments)
    grouped: dict[str, list[str]] = {}
    for department_name, roles in list_department_roles(session, entity_id=entity_id).items():
        if allowed is not None and department_name.casefold() not in allowed:
            continue
        for role in roles:
            grouped.setdefault(role, []).append(department_name)
    return [
        {"value": role, "label": role, "status": "active", "departments": ",".join(found)}
        for role, found in grouped.items()
    ]


def _labels_outside_department(
    session: Session,
    *,
    entity_id: int,
    process_setting: dict[str, Any],
    values: dict[str, Any],
    stored_values: dict[str, Any],
    allowed_departments: Iterable[str] | None,
    is_field: Callable[[Any, Any], bool],
    list_options: Callable[..., list[dict[str, str]]],
) -> list[str]:
    """Rotulos dos campos cujo valor nao pertence ao departamento do registo.

    Valor e departamento iguais ao gravado passam: um registo antigo continua editavel se a pessoa sair
    ou se o cargo deixar de existir.
    """
    department_keys = department_field_keys_v1(process_setting)

    def _departments(source: dict[str, Any]) -> set[str]:
        return {name for key in department_keys for name in _names(source.get(key))}

    same_departments = _departments(values) == _departments(stored_values)
    changed = [
        field
        for field in process_setting.get("process_field_options") or []
        if is_field(field, process_setting)
        and values.get(_key(field.get("key")))
        and not (same_departments and values[_key(field["key"])] == stored_values.get(_key(field["key"])))
    ]
    if not changed:
        return []
    options = list_options(session, entity_id=entity_id, departments=allowed_departments)
    chosen = _departments(values)
    accepted = {
        option["value"] for option in options if not department_keys or chosen & _names(option["departments"])
    }

    def _valid(raw: Any) -> bool:
        # Lista em checkbox grava "a, b".
        text = str(raw).strip()
        return text in accepted or all(name.strip() in accepted for name in text.split(","))

    return [str(field.get("label") or field["key"]) for field in changed if not _valid(values[_key(field["key"])])]


def people_outside_department_v1(
    session: Session,
    *,
    entity_id: int,
    process_setting: dict[str, Any],
    values: dict[str, Any],
    stored_values: dict[str, Any],
    allowed_departments: Iterable[str] | None = None,
) -> list[str]:
    """Rotulos dos campos cuja pessoa nao serve no departamento do registo."""
    return _labels_outside_department(
        session, entity_id=entity_id, process_setting=process_setting, values=values, stored_values=stored_values,
        allowed_departments=allowed_departments, is_field=is_record_people_field_v1,
        list_options=list_department_people_options,
    )


def roles_outside_department_v1(
    session: Session,
    *,
    entity_id: int,
    process_setting: dict[str, Any],
    values: dict[str, Any],
    stored_values: dict[str, Any],
    allowed_departments: Iterable[str] | None = None,
) -> list[str]:
    """Rotulos dos campos cujo cargo nao esta registado no departamento do registo."""
    return _labels_outside_department(
        session, entity_id=entity_id, process_setting=process_setting, values=values, stored_values=stored_values,
        allowed_departments=allowed_departments, is_field=is_record_role_field_v1,
        list_options=list_department_role_options,
    )


__all__ = [
    "DEPARTMENT_MEMBERS_LIST_SOURCE",
    "is_record_people_field_v1",
    "is_record_role_field_v1",
    "list_department_people_options",
    "list_department_role_options",
    "people_outside_department_v1",
    "roles_outside_department_v1",
]
