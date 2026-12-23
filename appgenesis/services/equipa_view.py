"""Equipa (menu equipa): os liderados de quem está a ver (docs/specs/equipa-v1.md).

Fonte única: entity_department_memberships, a mesma de Contactos. Uma linha por pessoa, só com os
departamentos que o utilizador lidera. Aqui só se grava a função no departamento e a configuração da
escala; quem entra ou sai do departamento decide-se em Contactos, e a disponibilidade é da própria pessoa. Sem utilizador, ou sem liderar nada, a lista é vazia.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.services.contactos_view import (
    COLUMN_FIELDS,
    STATE_STORAGE_KEY,
    _menu_config_list,
    _menu_fields,
    _record_id,
    multiply_pairs_text,
)
from appgenesis.services.department_memberships import (
    POSITIONS_SEPARATOR,
    led_department_ids,
    normalize_scale_rule_options,
    save_member_positions,
    save_member_scale_settings,
    split_department_rule_keys,
    split_positions,
)
from appgenesis.services.support_account import is_support_account_email

EQUIPA_MENU_KEY = "equipa"


def is_equipa_view(menu_key: Any) -> bool:
    return str(menu_key or "").strip().lower() == EQUIPA_MENU_KEY


def _key(item: Any) -> str:
    return str((item.get("field_key") or item.get("key") or "") if isinstance(item, dict) else "").strip().lower()


# ###################################################################################
# (1) QUEM LIDERO
# ###################################################################################
def load_led_memberships(
    session: Session, *, entity_id: Optional[int], user_id: Optional[int], include_self: bool = False
) -> tuple[Optional[int], dict[int, str], list[tuple[EntityDepartmentMembership, EntityMember]]]:
    """(pessoa do utilizador, departamentos ativos que lidera, vínculos ativos dos liderados por nome).

    Ficam de fora a conta de suporte, pessoas eliminadas ou inativas em Contactos e, sem include_self, o próprio.
    """
    if entity_id is None or user_id is None:
        return None, {}, []
    actor_id = session.scalar(
        select(EntityMember.id)
        .join(User, User.member_id == EntityMember.legacy_member_id)
        .where(User.id == int(user_id), EntityMember.entity_id == int(entity_id))
        .limit(1)
    )
    led = led_department_ids(session, entity_id=entity_id, entity_member_id=actor_id)
    if not led:
        return actor_id, {}, []
    departments = {
        int(key): str(name)
        for key, name in session.execute(
            select(Department.id, Department.name).where(
                Department.entity_id == int(entity_id), Department.id.in_(led), Department.is_active.is_(True)
            )
        ).all()
    }
    if not departments:
        return actor_id, {}, []
    link = EntityDepartmentMembership
    rows = session.execute(
        select(link, EntityMember)
        .join(EntityMember, (EntityMember.entity_id == link.entity_id) & (EntityMember.id == link.entity_member_id))
        .where(
            link.entity_id == int(entity_id),
            link.department_id.in_(departments),
            link.is_active.is_(True),
            *([] if include_self else [link.entity_member_id != actor_id]),
            EntityMember.deleted_at.is_(None),
        )
        .order_by(EntityMember.full_name, EntityMember.id)
    ).all()
    return actor_id, departments, [
        (membership, member)
        for membership, member in rows
        if not is_support_account_email(member.email)
        and str((member.profile_custom_fields or {}).get(STATE_STORAGE_KEY) or "") != "inativo"
    ]


# ###################################################################################
# (2) CONFIGURAÇÃO E LISTA
# ###################################################################################
def team_rule(rules: Any, fields: Any) -> Optional[dict[str, Any]]:
    """Grupo Multiplicar da Equipa: 1.º campo = departamento, 2.º = cargo; a função reconhece-se pela fonte.

    scale = {opção da escala: campo}, da configuração do grupo. Tirando esses, o 3.º campo é a disponibilidade.
    """
    for raw in rules if isinstance(rules, list) else []:
        if not isinstance(raw, dict):
            continue
        repeated = [str(key or "").strip().lower() for key in raw.get("repeated_field_keys") or []]
        keys, positions_key = split_department_rule_keys([key for key in repeated if key], fields)
        if _key(raw) and positions_key and len(keys) >= 2:
            scale = normalize_scale_rule_options(raw, keys[2:]).get("scale_fields", {})
            person = [key for key in keys[2:] if key not in scale.values()]
            return {
                "key": _key(raw), "department": keys[0], "role": keys[1], "positions": positions_key,
                "availability": person[0] if person else "", "scale": scale,
            }
    return None


def _config(session: Session, entity_id: int) -> tuple[list[Any], Optional[dict[str, Any]]]:
    fields = _menu_fields(session, EQUIPA_MENU_KEY, entity_id)
    return fields, team_rule(_menu_config_list(session, EQUIPA_MENU_KEY, entity_id, "process_quantity_fields"), fields)


# Limite dos números da escala (hierarquia, vezes a mais).
SCALE_NUMBER_MAX = 99


def _scale_text(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    return "" if value is None else str(value)


def _scale_value(field: dict[str, Any], raw: Any, stored: Any) -> Any:
    """Valor a gravar conforme o tipo do campo; None retira a opção. Raises ValueError se não for válido."""
    clean = str(raw if raw is not None else "").strip()
    field_type = str(field.get("field_type") or "").strip().lower()
    label = str(field.get("label") or field.get("key") or "")
    if field_type == "flag":
        return True if clean.lower() in {"1", "true", "sim", "on"} else None
    if not clean:
        return None
    if field_type == "number":
        if not (clean.isascii() and clean.isdigit()) or int(clean) > SCALE_NUMBER_MAX:
            raise ValueError(f"{label}: indique um número inteiro de 0 a {SCALE_NUMBER_MAX}.")
        return int(clean)
    # Uma opção já gravada que saiu da lista pode manter-se.
    if clean not in {str(item).strip() for item in field.get("manual_list_items") or []} | {_scale_text(stored)}:
        raise ValueError(f"{label}: escolha uma opção da lista.")
    return clean


def _load_team(
    session: Session, *, entity_id: int, user_id: Optional[int], rule: Optional[dict[str, Any]]
) -> tuple[Optional[int], dict[int, str], list[tuple[EntityDepartmentMembership, EntityMember]]]:
    """Com a configuração da escala, o líder também aparece: pode servir no departamento que lidera."""
    return load_led_memberships(
        session, entity_id=entity_id, user_id=user_id, include_self=bool(rule and rule["scale"])
    )


def list_team(session: Session, *, entity_id: int, viewer_user_id: Optional[int]) -> list[dict[str, Any]]:
    fields, rule = _config(session, entity_id)
    _, departments, rows = _load_team(session, entity_id=entity_id, user_id=viewer_user_id, rule=rule)
    if not rows:
        return []
    # Só saem os dados da pessoa que o menu tem como campos: a Equipa não é a ficha completa.
    columns = {_key(field): COLUMN_FIELDS[_key(field)] for field in fields if _key(field) in COLUMN_FIELDS}
    section_key = next(
        (_key(field) for field in fields if isinstance(field, dict) and field.get("field_type") == "header"), ""
    )
    records: dict[int, dict[str, Any]] = {}
    items: dict[int, list[dict[str, str]]] = {}
    for membership, member in rows:
        member_id = int(member.id)
        if member_id not in records:
            values = {}
            for field_key, column in columns.items():
                raw = getattr(member, column)
                clean = raw.isoformat() if hasattr(raw, "isoformat") else str(raw or "").strip()
                if clean:
                    values[field_key] = clean
            records[member_id] = {
                "record_id": _record_id(member),
                "created_at": member.created_at.isoformat() if member.created_at else "",
                "section_key": section_key,
                "state": "ativo",
                # Condição "Registo do utilizador": a lista já é só a equipa de quem está a ver.
                "created_by_user_id": viewer_user_id,
                "values": values,
            }
        if rule:
            settings = membership.scale_settings or {}
            items.setdefault(member_id, []).append({
                rule["department"]: departments[int(membership.department_id)],
                rule["role"]: str(membership.role_name),
                rule["positions"]: POSITIONS_SEPARATOR.join(split_positions(membership.positions or [])),
                **({rule["availability"]: str(membership.availability or "")} if rule["availability"] else {}),
                **{field_key: _scale_text(settings.get(name)) for name, field_key in rule["scale"].items()},
            })
    for member_id, member_items in items.items():
        member_items.sort(key=lambda item: (item[rule["department"]].casefold(), item[rule["role"]].casefold()))
        values = records[member_id]["values"]
        values[rule["key"]] = json.dumps(member_items, ensure_ascii=False)
        # Lista: a coluna do departamento mostra tudo (ex.: "Crianças — Colaborador — Professor(a)").
        values[rule["department"]] = multiply_pairs_text(
            member_items, [rule["department"], rule["role"], rule["positions"]]
        )
    return list(records.values())


def get_team_member(
    session: Session, *, entity_id: int, viewer_user_id: Optional[int], record_id: Any
) -> Optional[dict[str, Any]]:
    clean = str(record_id or "").strip()
    return next(
        (row for row in list_team(session, entity_id=entity_id, viewer_user_id=viewer_user_id) if row["record_id"] == clean),
        None,
    )


# ###################################################################################
# (3) GRAVAR A FUNÇÃO E A CONFIGURAÇÃO DA ESCALA
# ###################################################################################
def update_team_member(
    session: Session,
    *,
    entity_id: int,
    viewer_user_id: Optional[int],
    record_id: Any,
    payload: Any,
    editable: Optional[set[str]] = None,
) -> bool:
    """Grava a função e a escala das linhas enviadas. False: a pessoa não é da equipa de quem está a gravar.

    editable: campos que o perfil deixa alterar (None = todos os da Equipa); os outros são ignorados.
    Raises PermissionError (departamento que não lidera, mesmo sendo administrador) ou ValueError.
    """
    fields, rule = _config(session, entity_id)
    actor_id, led_names, rows = _load_team(session, entity_id=entity_id, user_id=viewer_user_id, rule=rule)
    clean_id = str(record_id or "").strip()
    member_id = next((int(member.id) for _, member in rows if _record_id(member) == clean_id), None)
    if member_id is None:
        return False
    if rule is None:
        raise ValueError("Falta configurar o campo da função no departamento.")
    try:
        items = json.loads(str(payload or "[]"))
    except (TypeError, ValueError):
        raise ValueError("Dados inválidos.") from None
    lines = [
        (str(item.get(rule["department"]) or ""), str(item.get(rule["role"]) or ""), item)
        for item in (items if isinstance(items, list) else [])
        if isinstance(item, dict)
    ]

    def _sent(item: dict[str, Any], field_key: str) -> bool:
        # Sem o campo na linha, ou sem permissão no perfil, o valor gravado mantém-se.
        return field_key in item and (editable is None or field_key in editable)

    # Valida a escala antes de gravar a função: ou fica tudo, ou não fica nada.
    by_key = {_key(field): field for field in fields if isinstance(field, dict)}
    stored = {
        (led_names[int(membership.department_id)].strip().lower(), str(membership.role_name)):
            membership.scale_settings or {}
        for membership, member in rows
        if int(member.id) == member_id
    }
    scale_rows = []
    for department, role, item in lines:
        current = stored.get((department.strip().lower(), role.strip()), {})
        changes = {
            name: _scale_value(by_key.get(field_key, {}), item[field_key], current.get(name))
            for name, field_key in rule["scale"].items()
            if _sent(item, field_key)
        }
        if changes:
            scale_rows.append((department, role, changes))
    target = {"entity_id": entity_id, "entity_member_id": member_id, "actor_entity_member_id": actor_id}
    save_member_positions(
        session,
        rows=[(d, r, item[rule["positions"]]) for d, r, item in lines if _sent(item, rule["positions"])],
        **target,
    )
    save_member_scale_settings(session, rows=scale_rows, **target)
    return True


# ###################################################################################
# (4) O QUE O PERFIL DEIXA ALTERAR
# ###################################################################################
def editable_fields(rules: Any, fields: Any, levels: Optional[dict[str, bool]]) -> set[str]:
    """Função e campos da escala que se podem alterar.

    Mandam o Objeto do perfil (levels: campo -> pode alterar; None = sem restrição) e o Só leitura do grupo.
    """
    rule = team_rule(rules, fields)
    if rule is None:
        return set()
    read_only = {
        str(key or "").strip().lower()
        for raw in rules
        if _key(raw) == rule["key"]
        for key in raw.get("read_only_fields") or []
    }
    return {
        key
        for key in (rule["positions"], *rule["scale"].values())
        if key not in read_only and (levels is None or bool(levels.get(key)))
    }


def mark_equipa_readonly_fields(menu_setting: dict[str, Any], levels: Optional[dict[str, bool]] = None) -> None:
    """Formulário da Equipa: tudo só leitura, exceto a função e a escala quando o perfil as deixa alterar."""
    if not is_equipa_view(menu_setting.get("key")):
        return
    # Quem está inativo não entra na Equipa: o cartão dos inativos estaria sempre vazio.
    menu_setting["hide_inactive_records"] = True
    # O Objeto do perfil já pode ter retirado campos da lista; a regra lê-se na lista completa.
    fields = (menu_setting.get("_objeto_full") or {}).get("process_additional_fields") or menu_setting.get(
        "process_additional_fields"
    )
    rules = menu_setting.get("process_quantity_fields")
    rule = team_rule(rules, fields)
    if rule is None:
        return
    editable = editable_fields(rules, fields, levels)
    own = [rule["positions"], *rule["scale"].values()]
    locked = [key for key in (rule["department"], rule["role"], rule["availability"]) if key]
    locked += [key for key in own if key not in editable]
    # Disponibilidade e escala que o Objeto do perfil escondeu saem da linha; ao gravar, mantêm o valor.
    shown = {_key(item) for item in menu_setting.get("process_additional_fields") or []}
    hidden = {key for key in (rule["availability"], *rule["scale"].values()) if key and key not in shown}
    menu_setting["process_quantity_fields"] = [
        {
            **raw,
            "repeated_field_keys": [key for key in raw.get("repeated_field_keys") or [] if key not in hidden],
            "read_only_fields": [
                key for key in dict.fromkeys([*(raw.get("read_only_fields") or []), *locked]) if key not in hidden
            ],
        }
        if _key(raw) == rule["key"]
        else raw
        for raw in rules
    ]
    in_rule = {*locked, *own}
    for list_key in ("process_visible_field_rows", "process_field_options", "process_additional_fields"):
        items = menu_setting.get(list_key)
        if isinstance(items, list):
            menu_setting[list_key] = [
                item
                if not isinstance(item, dict) or str(item.get("field_type") or "").lower() in {"header", "group"}
                # O bloco tranca-se por campo (read_only_fields). Com o departamento "só ver" no perfil,
                # object_readonly bloqueava o bloco inteiro e escondia a lista de funções.
                else {key: value for key, value in item.items() if key != "object_readonly"}
                if _key(item) in in_rule
                else {**item, "object_readonly": True}
                for item in items
            ]
