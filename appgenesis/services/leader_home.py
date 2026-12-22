"""Blocos do Home para o líder de departamento (docs/specs/home-lider-v1.md).

O cargo "Líder" diz quem são os liderados; tudo é filtrado no servidor, por entidade ativa e
departamentos liderados.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from appgenesis.models import EntityMember, User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from appgenesis.services.contactos_view import STATE_STORAGE_KEY
from appgenesis.services.department_memberships import led_department_ids
from appgenesis.services.support_account import is_support_account_email


# ###################################################################################
# (1) LIDERADOS
# ###################################################################################
def load_leader_team_v1(session: Any, *, entity_id: int | None, user_id: int | None) -> dict[str, Any] | None:
    """Departamentos liderados e respetivos liderados. None quando o utilizador não lidera nada.

    Uma pessoa em dois departamentos conta uma vez. Ficam de fora o próprio líder, a conta de
    suporte, pessoas eliminadas ou inativas em Contactos e vínculos ou departamentos inativos.
    """
    if entity_id is None or user_id is None:
        return None
    actor_id = session.scalar(
        select(EntityMember.id)
        .join(User, User.member_id == EntityMember.legacy_member_id)
        .where(User.id == int(user_id), EntityMember.entity_id == int(entity_id))
        .limit(1)
    )
    led = led_department_ids(session, entity_id=entity_id, entity_member_id=actor_id)
    if not led:
        return None
    departments = dict(
        session.execute(
            select(Department.id, Department.name).where(
                Department.entity_id == int(entity_id),
                Department.id.in_(led),
                Department.is_active.is_(True),
            )
        ).all()
    )
    if not departments:
        return None
    link = EntityDepartmentMembership
    rows = session.execute(
        select(link.department_id, link.availability, EntityMember)
        .join(EntityMember, (EntityMember.entity_id == link.entity_id) & (EntityMember.id == link.entity_member_id))
        .where(
            link.entity_id == int(entity_id),
            link.department_id.in_(departments),
            link.is_active.is_(True),
            link.entity_member_id != actor_id,
            EntityMember.deleted_at.is_(None),
        )
        .order_by(EntityMember.full_name, EntityMember.id)
    ).all()
    people: dict[int, dict[str, Any]] = {}
    for department_id, availability, member in rows:
        fields = member.profile_custom_fields or {}
        if is_support_account_email(member.email) or str(fields.get(STATE_STORAGE_KEY) or "") == "inativo":
            continue
        person = people.setdefault(
            int(member.id),
            {
                "name": str(member.full_name or ""),
                "legacy_member_id": member.legacy_member_id,
                "departments": set(),
                "missing_availability": False,
            },
        )
        person["departments"].add(str(departments[department_id]))
        if not str(availability or "").strip():
            person["missing_availability"] = True
    user_ids = {
        int(member_id): int(found_user_id)
        for found_user_id, member_id in session.execute(
            select(User.id, User.member_id).where(
                User.member_id.in_([p["legacy_member_id"] for p in people.values() if p["legacy_member_id"]])
            )
        ).all()
    }
    for person in people.values():
        person["user_id"] = user_ids.get(person["legacy_member_id"])
    return {"departments": sorted(str(name) for name in departments.values()), "people": list(people.values())}


# ###################################################################################
# (2) BLOCOS
# ###################################################################################
def _team_block(team: dict[str, Any]) -> dict[str, Any]:
    show_department = len(team["departments"]) > 1
    return {
        "total": len(team["people"]),
        "missing": [
            {"name": p["name"], "departments": ", ".join(sorted(p["departments"])) if show_department else ""}
            for p in team["people"]
            if p["missing_availability"]
        ],
    }


def build_leader_home_v1(session: Any, *, entity_id: int | None, user_id: int | None) -> dict[str, Any] | None:
    team = load_leader_team_v1(session, entity_id=entity_id, user_id=user_id)
    if team is None:
        return None
    return {"departments": team["departments"], "blocks": [{"key": "equipa", **_team_block(team)}]}
