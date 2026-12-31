"""Campos que faltam num pedido do Adam, com as listas à escolha. O site e o app desenham o mesmo formulário."""
from typing import Any

from fastapi import HTTPException

from appgenesis.admin_subprocesses.repositories.functions_repository import active_role_values
from appgenesis.services.department_memberships import list_member_departments
from .catalog import REGISTRY
from .diagnostics import collaborators, visible_departments
from .presentation import FIELD_LABELS

MAX_TEXT = 300
# Ações que também servem para departamentos inativos. Eliminar é só para inativos.
WITH_INACTIVE = frozenset({
    "department.set_status", "department.update_description", "department.memberships", "user.remove_department",
})
ONLY_INACTIVE = frozenset({"department.delete"})
ROLE_LISTS = frozenset({"user.assign_department", "user.remove_department"})
MEMBERS_OF_DEPARTMENT = "user.remove_department"


def _sorted(labels) -> list[str]:
    return sorted({str(label).strip() for label in labels if str(label or "").strip()}, key=str.casefold)


def _departments(session, ctx, key) -> list[str]:
    def wanted(status):
        return status != "ativo" if key in ONLY_INACTIVE else status == "ativo" or key in WITH_INACTIVE

    return _sorted(row["label"] for row in visible_departments(session, ctx) if wanted(row.get("status")))


def _collaborators(session, ctx, department: str) -> list[dict[str, str]]:
    # Âmbito sempre aplicado em collaborators(): admin = todos; líder = só as equipas que lidera.
    wanted = department.strip().casefold()
    return [
        {"value": f"#{local_id}", "label": f"{name.strip()} (#{local_id})"}
        for local_id, name, member_id in collaborators(session, ctx)
        if not wanted or any(
            str(name_ or "").strip().casefold() == wanted
            for name_, _ in list_member_departments(session, entity_id=ctx.entity_id, entity_member_id=member_id))
    ]


def _options(session, ctx, key, name, by_department, department) -> tuple[list[dict[str, str]], str, str] | None:
    """(opções, convite, texto sem opções), ou None num campo de escrita livre."""
    if name == "user":
        if by_department and not department:
            return [], "", "Escolha primeiro um departamento"
        empty = "Nenhum colaborador com vínculo neste departamento" if by_department else "Nenhum colaborador disponível"
        return _collaborators(session, ctx, department if by_department else ""), "Escolha um colaborador", empty
    if name == "department":
        labels, prompt, empty = _departments(session, ctx, key), "Escolha um departamento", "Nenhum departamento disponível"
    elif name == "role" and key in ROLE_LISTS:
        labels = _sorted(label for _, label in active_role_values(session, ctx.entity_id).values())
        prompt, empty = "Escolha um cargo", "Nenhum cargo disponível"
    elif name == "status" and key == "department.set_status":
        labels, prompt, empty = ["Ativo", "Inativo"], "Escolha ativo ou inativo", ""
    else:
        return None
    return [{"value": label, "label": label} for label in labels], prompt, empty


def build(session, ctx, status: dict[str, Any], key: str, only: list[str], department: str = "") -> dict[str, Any]:
    """`status` já traz só as capacidades desta pessoa. `only`: os campos que faltam; vazio são todos."""
    capability = next((item for item in status["capabilities"] if item["key"] == key), None)
    if not status["available"] or capability is None or key not in REGISTRY:
        raise HTTPException(403, "Capacidade indisponível ou sem autorização.")
    names = only or list(REGISTRY[key].inputs)
    if set(names) - {*REGISTRY[key].inputs, *REGISTRY[key].optional}:
        raise HTTPException(422, "Parâmetros desconhecidos.")
    # Retirar um vínculo: as pessoas dependem do departamento escolhido no mesmo formulário.
    by_department = key == MEMBERS_OF_DEPARTMENT and "user" in names and ("department" in names or bool(department))
    fields = []
    for name in names:
        listed = _options(session, ctx, key, name, by_department, department)
        options, prompt, empty = listed or ([], "", "")
        fields.append({
            "name": name, "label": FIELD_LABELS.get(name, name), "type": "text" if listed is None else "list",
            "options": options, "prompt": prompt if options else empty, "max_length": MAX_TEXT,
            "refresh": name == "department" and by_department,
        })
    return {"capability": key, "label": capability["label"], "fields": fields}
