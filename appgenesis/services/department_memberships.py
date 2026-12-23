"""Departamentos de uma pessoa na entidade (varios, cada um com cargo).

Fonte unica: entity_department_memberships. Quem grava e o lider do departamento
(vinculo ativo com cargo LEADER_ROLE nesse departamento). O colaborador so le.
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.services.entity_scoped_sync import next_entity_id

LEADER_ROLE = "Líder"

# Valor de rule["read_only_source"] (Configuração dos campos > Multiplicar > Só leitura):
# o grupo Multiplicar de Meus dados mostra os departamentos da pessoa, sem edição.
READ_ONLY_SOURCE_CONTACTOS_DEPARTAMENTOS = "contactos_departamentos"

# Fonte de lista "Cargos do departamento": opcoes = cargos registados em Definicoes > Departamentos.
DEPARTMENT_ROLES_LIST_SOURCE = "department_roles"
# Varios cargos num so valor de texto (formulario, lista e Meus dados).
POSITIONS_SEPARATOR = " · "
# Dados da pessoa no departamento, que se mantem quando so muda o cargo.
MEMBER_ROW_DATA = ("availability", "scale_link_entity_member_id", "positions", "scale_settings")


# ###################################################################################
# (1) CARGOS DO DEPARTAMENTO (POSICOES DA PESSOA)
# ###################################################################################
def split_department_rule_keys(repeated: list[str], fields: Any) -> tuple[list[str], str]:
    """(campos por ordem do contrato, campo dos cargos do departamento).

    O campo com a fonte "Cargos do departamento" reconhece-se pela fonte e nao conta para a ordem
    departamento, cargo, disponibilidade, ligacao.
    """
    sources = {
        str(item.get("key") or "").strip().lower(): str(item.get("list_source_type") or "").strip().lower()
        for item in (fields if isinstance(fields, list) else [])
        if isinstance(item, dict)
    }
    positions_key = next((key for key in repeated if sources.get(key) == DEPARTMENT_ROLES_LIST_SOURCE), "")
    return [key for key in repeated if key != positions_key], positions_key


def normalize_scale_rule_options(raw_rule: Any, repeated_field_keys: list[str]) -> dict[str, Any]:
    """Opcoes do grupo usadas pela Equipa (docs/specs/equipa-v1.md); ausentes nos outros grupos.

    scale_fields: {opcao da escala: campo do grupo}. row_group_key: Grupo cujos campos se recolhem dentro da linha.
    """
    raw_fields = raw_rule.get("scale_fields") if isinstance(raw_rule, dict) else None
    options: dict[str, Any] = {}
    scale_fields: dict[str, str] = {}
    for raw_name, raw_key in (raw_fields if isinstance(raw_fields, dict) else {}).items():
        name, key = str(raw_name or "").strip().lower(), str(raw_key or "").strip().lower()
        if name and key in repeated_field_keys and key not in scale_fields.values():
            scale_fields[name] = key
    if scale_fields:
        options["scale_fields"] = scale_fields
    row_group_key = str((raw_rule or {}).get("row_group_key") or "").strip().lower()
    if row_group_key:
        options["row_group_key"] = row_group_key
    return options


def split_positions(raw: Any) -> list[str]:
    """Nomes sem vazios nem repetidos, a partir da lista gravada ou do texto do formulario."""
    values = raw if isinstance(raw, list) else str(raw or "").split(POSITIONS_SEPARATOR.strip())
    return list(dict.fromkeys(clean for clean in (str(value or "").strip() for value in values) if clean))


def _department_role_rows(session: Session, entity_id: int) -> tuple[str, dict[str, list[dict[str, Any]]]]:
    """(campo do cargo, {departamento ativo: linhas do grupo Multiplicar do cabecalho Departamentos})."""
    from appgenesis.menu_settings import _menu_rows_for_entity, _parse_menu_config

    config = next(
        (
            _parse_menu_config(row.menu_config)
            for row in _menu_rows_for_entity(session, int(entity_id))
            if row.menu_key == "sessoes"
        ),
        {},
    )
    rule = next(
        (
            rule for rule in config.get("process_quantity_fields") or []
            if isinstance(rule, dict) and rule.get("header_key") == "custom_departamentos" and rule.get("repeated_field_keys")
        ),
        None,
    )
    if rule is None:
        return "", {}
    storage_key = f"quantity__sessoes__{rule['key']}"
    result: dict[str, list[dict[str, Any]]] = {}
    for name, raw_values in session.execute(
        select(Department.name, Department.dynamic_values)
        .where(Department.entity_id == int(entity_id), Department.is_active.is_(True))
        .order_by(Department.name)
    ).all():
        try:
            items = json.loads(json.loads(raw_values or "{}").get(storage_key) or "[]")
        except (AttributeError, TypeError, ValueError):
            items = []
        result[str(name).strip()] = [item for item in items if isinstance(item, dict)]
    return rule["repeated_field_keys"][0], result


def list_department_roles(session: Session, *, entity_id: int) -> dict[str, list[str]]:
    """{nome do departamento ativo: cargos}, lidos de Definicoes > Departamentos."""
    field_key, departments = _department_role_rows(session, entity_id)
    roles = {name: split_positions([row.get(field_key) for row in rows]) for name, rows in departments.items()}
    return {name: names for name, names in roles.items() if names}


def list_department_role_values(session: Session, *, entity_id: int, value_key: str) -> dict[tuple[str, str], str]:
    """{(departamento, cargo): valor de outro campo da mesma linha}."""
    field_key, departments = _department_role_rows(session, entity_id)
    return {
        (name, str(row.get(field_key) or "").strip()): str(row.get(value_key) or "").strip()
        for name, rows in departments.items() for row in rows
    }


def _active_memberships(
    session: Session, entity_id: int, entity_member_id: int
) -> dict[tuple[str, str], EntityDepartmentMembership]:
    """{(departamento em minusculas, cargo): vinculo ativo da pessoa}."""
    return {
        (str(name).strip().lower(), membership.role_name): membership
        for membership, name in session.execute(
            select(EntityDepartmentMembership, Department.name)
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
        ).all()
    }


def save_member_scale_settings(
    session: Session,
    *,
    entity_id: int,
    entity_member_id: int,
    rows: Iterable[tuple[str, str, dict[str, Any]]],
    actor_entity_member_id: Optional[int],
) -> None:
    """Grava a configuracao da escala por linha (departamento, cargo, {opcao: valor}). None retira a opcao.

    E da pessoa no departamento: com dois cargos no mesmo departamento, fica igual nas duas linhas.
    Raises PermissionError (nao lidera o departamento).
    """
    memberships = _active_memberships(session, entity_id, entity_member_id)
    # Compara com o que estava gravado antes do pedido: a linha que nao mudou nao repoe o valor antigo na outra.
    stored = {key: dict(membership.scale_settings or {}) for key, membership in memberships.items()}
    led: set[int] | None = None
    for department_name, role_name, changes in rows:
        key = (str(department_name or "").strip().lower(), str(role_name or "").strip())
        if key not in memberships:
            continue
        wanted = {name: value for name, value in {**stored[key], **changes}.items() if value is not None}
        if wanted == stored[key]:
            continue
        department_id = int(memberships[key].department_id)
        if led is None:
            led = led_department_ids(session, entity_id=entity_id, entity_member_id=actor_entity_member_id)
        if department_id not in led:
            raise PermissionError("so o lider do departamento pode configurar a escala")
        for membership in memberships.values():
            if int(membership.department_id) == department_id:
                membership.scale_settings = dict(wanted) or None
    session.flush()


def save_member_positions(
    session: Session,
    *,
    entity_id: int,
    entity_member_id: int,
    rows: Iterable[tuple[str, str, Any]],
    actor_entity_member_id: Optional[int],
    can_manage_all: bool = False,
) -> None:
    """Grava os cargos do departamento por linha (departamento, cargo, posicoes), depois dos vinculos.

    So aceita cargos registados no departamento; um cargo ja gravado que saiu da lista pode manter-se.
    Raises PermissionError (nao lidera o departamento) ou ValueError (cargo que nao existe).
    """
    memberships = _active_memberships(session, entity_id, entity_member_id)
    roles: dict[str, list[str]] | None = None
    led: set[int] | None = None
    for department_name, role_name, raw_positions in rows:
        membership = memberships.get((str(department_name or "").strip().lower(), str(role_name or "").strip()))
        if membership is None:
            continue
        stored, wanted = split_positions(membership.positions or []), split_positions(raw_positions)
        if set(wanted) == set(stored):
            continue
        if not can_manage_all:
            if led is None:
                led = led_department_ids(session, entity_id=entity_id, entity_member_id=actor_entity_member_id)
            if int(membership.department_id) not in led:
                raise PermissionError("so o lider do departamento pode atribuir os cargos do departamento")
        if roles is None:
            roles = {
                name.lower(): names for name, names in list_department_roles(session, entity_id=entity_id).items()
            }
        allowed = {*roles.get(str(department_name).strip().lower(), []), *stored}
        invalid = [name for name in wanted if name not in allowed]
        if invalid:
            raise ValueError(f"{', '.join(invalid)} não existe nos cargos do departamento {department_name}.")
        membership.positions = wanted or None
    session.flush()


# ###################################################################################
# (2) VINCULOS DA PESSOA
# ###################################################################################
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
            EntityDepartmentMembership.positions,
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
            "positions": split_positions(row.positions or []),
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
    positions_field: str = "",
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
        if positions_field:
            item[positions_field] = POSITIONS_SEPARATOR.join(row["positions"])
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
        # So mudou o cargo (sai uma linha e entra outra no mesmo departamento): os dados da pessoa passam para a nova.
        left = [current[key] for key in to_remove if key[0] == dept_id]
        role_changed = len(left) == 1 and sum(1 for key in to_add if key[0] == dept_id) == 1
        kept = next((row for key, row in current.items() if key[0] == dept_id and key not in to_remove), None)
        carried: dict[str, Any] = {}
        if role_changed:
            carried = {name: getattr(left[0], name) for name in MEMBER_ROW_DATA}
        elif kept is not None:
            carried = {"scale_settings": kept.scale_settings}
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
            # vinculo novo: os cargos e a configuracao da escala antigos nao voltam sozinhos
            for name, value in {"positions": None, "scale_settings": None, **carried}.items():
                setattr(existing, name, value)
            continue
        session.add(
            EntityDepartmentMembership(
                entity_id=int(entity_id),
                id=next_entity_id(session, int(entity_id), "entity_department_memberships"),
                entity_member_id=int(entity_member_id),
                department_id=dept_id,
                role_name=role,
                is_active=True,
                **carried,
            )
        )
    session.flush()


__all__ = [
    "LEADER_ROLE",
    "led_department_ids",
    "list_member_departments",
    "replace_member_departments",
]
