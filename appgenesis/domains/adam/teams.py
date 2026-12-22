"""Consultas sobre pessoas e equipas. Administrador: a entidade. Líder: só os departamentos que lidera."""
from sqlalchemy import select

from appgenesis.models import EntityMember
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from appgenesis.services.department_memberships import LEADER_ROLE
from . import diagnostics as d

TEAM_CAPABILITIES = frozenset({"team.list", "department.leader", "department.memberships", "collaborator.count"})


def _links(session, ctx, department_ids):
    """(departamento, pessoa, nome, cargo) dos vínculos ativos."""
    if not department_ids:
        return []
    link = EntityDepartmentMembership
    return session.execute(
        select(link.department_id, link.entity_member_id, EntityMember.full_name, link.role_name)
        .join(EntityMember, (EntityMember.entity_id == link.entity_id) & (EntityMember.id == link.entity_member_id))
        .where(link.entity_id == ctx.entity_id, link.department_id.in_(department_ids),
               link.is_active.is_(True), EntityMember.deleted_at.is_(None))
        .order_by(EntityMember.full_name, link.role_name)
    ).all()


def _plural(total, one, many):
    return f"{total} {one if total == 1 else many}"


def _department(session, ctx, params):
    return d._pick(d.team_departments(session, ctx), params["department"], option_field="department")


def _team(session, ctx):
    led = d.led_ids(session, ctx)
    if not led:
        return d.result("Não lidera nenhum departamento.")
    links = _links(session, ctx, led)
    names = {int(row["key"]): row["label"] for row in d.departments(session, ctx)}
    people = len({member for _, member, _, _ in links})
    return d.result(
        f"A sua equipa tem {_plural(people, 'pessoa', 'pessoas')}.",
        [{"department": names.get(department, "Departamento"),
          "people": [f"{name} — {role}" for link, _, name, role in links if link == department]}
         for department in sorted(led, key=lambda item: names.get(item, ""))],
    )


def _leader(session, ctx, params):
    row, error = _department(session, ctx, params)
    if error:
        return error
    names = [name for _, _, name, role in _links(session, ctx, {int(row["key"])}) if role == LEADER_ROLE]
    if not names:
        return d.result(f"{row['label']} não tem líder definido.", [{"department": row["label"]}], "CONFIGURACAO_INCOMPLETA")
    return d.result(f"{'Líder' if len(names) == 1 else 'Líderes'} de {row['label']}: {', '.join(names)}.",
                    [{"department": row["label"], "leaders": names}])


def _memberships(session, ctx, params):
    row, error = _department(session, ctx, params)
    if error:
        return error
    links = _links(session, ctx, {int(row["key"])})
    if not links:
        return d.result("Sem vínculos ativos neste departamento.")
    people = len({member for _, member, _, _ in links})
    return d.result(f"{row['label']} tem {_plural(people, 'pessoa', 'pessoas')}.",
                    [{"member": str(name), "role": str(role)} for _, _, name, role in links])


def _count(session, ctx, params):
    if params.get("department", "").strip():
        row, error = _department(session, ctx, params)
        if error:
            return error
        people = {member for _, member, _, _ in _links(session, ctx, {int(row["key"])})}
        return d.result(f"{row['label']} tem {_plural(len(people), 'pessoa', 'pessoas')}.")
    total = _plural(len(d.collaborators(session, ctx)), "colaborador", "colaboradores")
    return d.result(f"A entidade tem {total}." if ctx.admin else f"Os departamentos que lidera têm {total}.")


def inspect_team(session, ctx, key, params):
    if key == "team.list":
        return _team(session, ctx)
    if key == "department.leader":
        return _leader(session, ctx, params)
    if key == "department.memberships":
        return _memberships(session, ctx, params)
    return _count(session, ctx, params)
