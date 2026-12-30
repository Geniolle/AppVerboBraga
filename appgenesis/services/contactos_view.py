"""Contactos (menu membresia): view das pessoas da entidade sobre Meus dados.

Fonte unica: entity_members. Os dados pessoais vem de Meus dados (colunas da pessoa e
profile_custom_fields com as mesmas chaves custom_*). So o administrador grava aqui, e apenas os
campos do administrador e o Estado (chaves contactos__*, que Meus dados nao mostra nem apaga).
Campo do administrador = campo da Configuracao dos campos de Contactos que nao existe em Meus dados
(nada fixo no codigo: criar um campo so em Contactos torna-o editavel aqui).
Nao se criam pessoas em Contactos: entram por conta ou convite.
"""

from __future__ import annotations

import json
import unicodedata
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import SidebarMenuSetting, User
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember
from appgenesis.services.department_memberships import (
    POSITIONS_SEPARATOR,
    replace_member_departments,
    save_member_positions,
    split_department_rule_keys,
    split_positions,
)
from appgenesis.services.support_account import is_support_account_email

CONTACTOS_VIEW_MENU_KEY = "membresia"
CONTACTOS_SECTION_KEY = "custom_membresia_bp"
RECORD_ID_PREFIX = "p"
# Campos de Contactos que vem das colunas da pessoa (em Meus dados sao campos fixos).
COLUMN_FIELDS = {
    "custom_nome": "full_name",
    "custom_email": "email",
    "custom_telefone": "primary_phone",
    "custom_data_nascimento": "birth_date",
}
MEU_PERFIL_MENU_KEY = "meu_perfil"
# Prefixo fora de custom_ para a limpeza de Meus dados nao apagar os campos do administrador.
ADMIN_STORAGE_PREFIX = "contactos__"
STATUS_FIELD_KEY = "custom_estado"
STATE_STORAGE_KEY = "contactos__estado"
MEU_PERFIL_QUANTITY_PREFIX = "quantity__meu_perfil__"
# Multiplicar de Contactos: os blocos (JSON) ficam em quantity__membresia__<regra>, como em Meus dados.
MEMBRESIA_QUANTITY_PREFIX = "quantity__membresia__"
DEPARTMENT_RULE_KEY = "departamento_cargo"  # Multiplicar de Departamento + Cargo: fonte = entity_department_memberships
_NON_DATA_FIELD_TYPES = {"header", "group"}


def _field_keys(fields: Any) -> list[str]:
    return [
        str(item.get("key") or "").strip().lower()
        for item in (fields if isinstance(fields, list) else [])
        if isinstance(item, dict)
        and str(item.get("key") or "").strip()
        and str(item.get("field_type") or "").strip().lower() not in _NON_DATA_FIELD_TYPES
    ]


def is_contactos_admin_item(item: Any) -> bool:
    """Campo de Meus dados que o administrador grava em Contactos: so exibicao em Meus dados."""
    return isinstance(item, dict) and bool(item.get("contactos_admin"))


def admin_field_keys(contactos_fields: Any, meu_perfil_fields: Any) -> list[str]:
    """Campos de Contactos que nao existem em Meus dados. Sem Meus dados: nenhum (tudo so exibicao)."""
    if not _field_keys(meu_perfil_fields):
        return []
    own_meu_perfil_fields = [
        item for item in (meu_perfil_fields if isinstance(meu_perfil_fields, list) else [])
        if not is_contactos_admin_item(item)
    ]
    meu_perfil_keys = set(_field_keys(own_meu_perfil_fields))
    return [
        key
        for key in _field_keys(contactos_fields)
        if key not in meu_perfil_keys and key not in COLUMN_FIELDS and key != STATUS_FIELD_KEY
    ]


def meus_dados_admin_values(raw_profile_fields: dict[str, Any]) -> dict[str, str]:
    """Valores do administrador (contactos__<chave>) para Meus dados, com a chave custom_<chave>. Sem o Estado."""
    values: dict[str, str] = {}
    for storage_key, stored_value in raw_profile_fields.items():
        if storage_key.startswith(ADMIN_STORAGE_PREFIX) and storage_key != STATE_STORAGE_KEY:
            values["custom_" + storage_key[len(ADMIN_STORAGE_PREFIX):]] = str(stored_value)
    return values


def admin_storage_key(field_key: str) -> str:
    clean = str(field_key or "").strip().lower()
    return ADMIN_STORAGE_PREFIX + (clean[len("custom_"):] if clean.startswith("custom_") else clean)


def _menu_fields(session: Session, menu_key: str, entity_id: Optional[int]) -> list[dict[str, Any]]:
    return _menu_config_list(session, menu_key, entity_id, "additional_fields")


def _menu_config_list(session: Session, menu_key: str, entity_id: Optional[int], list_key: str) -> list[Any]:
    rows = session.execute(
        select(SidebarMenuSetting.entity_id, SidebarMenuSetting.menu_config).where(
            SidebarMenuSetting.menu_key == menu_key, SidebarMenuSetting.is_deleted.is_(False)
        )
    ).all()
    # Linha da propria entidade primeiro; Meus dados e uma configuracao global.
    rows = sorted(rows, key=lambda row: 0 if entity_id is not None and int(row[0]) == int(entity_id) else 1)
    for _, raw_config in rows:
        try:
            config = json.loads(raw_config or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(config, dict) and isinstance(config.get(list_key), list):
            return config[list_key]
    return []


def _admin_fields(session: Session, entity_id: int) -> dict[str, str]:
    keys = admin_field_keys(
        _menu_fields(session, CONTACTOS_VIEW_MENU_KEY, entity_id),
        _menu_fields(session, MEU_PERFIL_MENU_KEY, None),
    )
    return {key: admin_storage_key(key) for key in keys}


def _quantity_rules(session: Session, entity_id: Optional[int]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    for raw in _menu_config_list(session, CONTACTOS_VIEW_MENU_KEY, entity_id, "process_quantity_fields"):
        if not isinstance(raw, dict):
            continue
        key = str(raw.get("key") or "").strip().lower()
        repeated = [
            str(item or "").strip().lower()
            for item in (raw.get("repeated_field_keys") or [])
            if str(item or "").strip()
        ]
        if key and repeated:
            rule: dict[str, Any] = {"key": key, "repeated": repeated}
            if key == DEPARTMENT_RULE_KEY:
                _, positions_key = split_department_rule_keys(
                    repeated, _menu_fields(session, CONTACTOS_VIEW_MENU_KEY, entity_id)
                )
                if positions_key:
                    rule["positions_key"] = positions_key
                    rule["positions_read_only"] = positions_key in (raw.get("read_only_fields") or [])
            rules.append(rule)
    return rules


def multiply_pairs_text(items: list[Any], repeated: list[str]) -> str:
    """Uma linha por bloco, campos unidos por ' — ' (ex.: 'Criancas — Colaborador, Diaconato — Lider')."""
    parts: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        pair = [str(item.get(key) or "").strip() for key in repeated]
        pair = [value for value in pair if value]
        if pair:
            parts.append(" — ".join(pair))
    return ", ".join(parts)


def is_contactos_view(menu_key: Any) -> bool:
    return str(menu_key or "").strip().lower() == CONTACTOS_VIEW_MENU_KEY


def _record_id(member: EntityMember) -> str:
    return f"{RECORD_ID_PREFIX}{int(member.id)}"


def _member_state(fields: dict[str, Any]) -> str:
    return "inativo" if str(fields.get(STATE_STORAGE_KEY) or "") == "inativo" else "ativo"


def _people(session: Session, entity_id: int) -> list[EntityMember]:
    rows = session.scalars(
        select(EntityMember).where(EntityMember.entity_id == int(entity_id), EntityMember.deleted_at.is_(None))
    ).all()
    return [row for row in rows if not is_support_account_email(row.email)]


def _to_record(
    member: EntityMember,
    user_id: Optional[int],
    admin_fields: dict[str, str],
    quantity_rules: Optional[list[dict[str, Any]]] = None,
    departments: Optional[list[tuple[str, ...]]] = None,
) -> dict[str, Any]:
    fields = dict(member.profile_custom_fields or {})
    values: dict[str, str] = {
        key: str(value) for key, value in fields.items() if key.startswith("custom_") and str(value or "").strip()
    }
    for storage_key, value in fields.items():
        if storage_key.startswith(MEU_PERFIL_QUANTITY_PREFIX) and value:
            values[storage_key[len(MEU_PERFIL_QUANTITY_PREFIX):]] = str(value)
    for field_key, column in COLUMN_FIELDS.items():
        raw = getattr(member, column)
        clean = raw.isoformat() if hasattr(raw, "isoformat") else str(raw or "").strip()
        if clean:
            values[field_key] = clean
    for field_key, storage_key in admin_fields.items():
        if str(fields.get(storage_key) or "").strip():
            values[field_key] = str(fields[storage_key])
    for storage_key, value in fields.items():
        if storage_key.startswith(MEMBRESIA_QUANTITY_PREFIX) and str(value or "").strip():
            values[storage_key[len(MEMBRESIA_QUANTITY_PREFIX):]] = str(value)
    if departments is not None:
        # Depois dos blocos gravados: a tabela manda (uma copia antiga de departamento_cargo nao a substitui).
        # Campos da linha pela ordem da regra (1.o departamento, 2.o cargo, 3.o disponibilidade, 4.o ligacao).
        keys = _department_rule_keys(quantity_rules)
        values[DEPARTMENT_RULE_KEY] = json.dumps(
            [{key: value for key, value in zip(keys, row) if key and value} for row in departments],
            ensure_ascii=False,
        )
    # Lista: cada bloco numa linha; a coluna do primeiro campo repetido mostra os pares.
    for rule in quantity_rules or []:
        try:
            items = json.loads(values.get(rule["key"]) or "[]")
        except (TypeError, ValueError):
            items = []
        text = multiply_pairs_text(items if isinstance(items, list) else [], rule["repeated"])
        if text:
            values[rule["repeated"][0]] = text
    state = _member_state(fields)
    values[STATUS_FIELD_KEY] = "Inativo" if state == "inativo" else "Ativo"
    return {
        "record_id": _record_id(member),
        "created_at": member.created_at.isoformat() if getattr(member, "created_at", None) else "",
        "section_key": CONTACTOS_SECTION_KEY,
        "state": state,
        # Condicao "Registo do utilizador": o contacto da propria pessoa.
        "created_by_user_id": user_id,
        "values": values,
    }


def _user_ids_by_member(session: Session, legacy_ids: list[int]) -> dict[int, int]:
    if not legacy_ids:
        return {}
    rows = session.execute(select(User.member_id, User.id).where(User.member_id.in_(legacy_ids))).all()
    return {int(member_id): int(user_id) for member_id, user_id in rows}


def _department_rule_keys(quantity_rules: Optional[list[dict[str, Any]]]) -> list[str]:
    """Campos da regra de departamentos de Contactos (configuracao); sem regra, departamento + cargo.

    5.a posicao = campo dos cargos do departamento (so quando configurado); lugares sem campo ficam vazios.
    """
    for rule in quantity_rules or []:
        if rule.get("key") == DEPARTMENT_RULE_KEY and len(rule.get("repeated") or []) >= 2:
            positions_key = rule.get("positions_key")
            keys = [key for key in rule["repeated"] if key != positions_key][:4]
            return [*keys, *[""] * (4 - len(keys)), positions_key] if positions_key else keys
    return ["custom_departamento", "custom_funcao"]


def _departments_by_member(session: Session, entity_id: int) -> dict[int, list[tuple[str, ...]]]:
    """(departamento, cargo, disponibilidade, nome da ligacao de escala, cargos do departamento) por pessoa."""
    from sqlalchemy.orm import aliased

    from appgenesis.models.department import Department

    link_member = aliased(EntityMember)
    rows = session.execute(
        select(
            EntityDepartmentMembership.entity_member_id,
            Department.name,
            EntityDepartmentMembership.role_name,
            EntityDepartmentMembership.availability,
            link_member.full_name,
            EntityDepartmentMembership.positions,
        )
        .join(
            Department,
            (Department.entity_id == EntityDepartmentMembership.entity_id)
            & (Department.id == EntityDepartmentMembership.department_id),
        )
        .outerjoin(
            link_member,
            (link_member.entity_id == EntityDepartmentMembership.entity_id)
            & (link_member.id == EntityDepartmentMembership.scale_link_entity_member_id),
        )
        .where(
            EntityDepartmentMembership.entity_id == int(entity_id),
            EntityDepartmentMembership.is_active.is_(True),
        )
        .order_by(Department.name, EntityDepartmentMembership.role_name)
    ).all()
    grouped: dict[int, list[tuple[str, ...]]] = {}
    for member_id, dept_name, role, availability, link_name, positions in rows:
        grouped.setdefault(int(member_id), []).append(
            (
                str(dept_name), str(role), str(availability or ""), str(link_name or ""),
                POSITIONS_SEPARATOR.join(split_positions(positions or [])),
            )
        )
    return grouped


def _name_sort_key(record: dict[str, Any]) -> tuple[bool, str, str]:
    # A-Z pelo nome, sem maiusculas nem acentos; sem nome vai para o fim.
    name = str(record["values"].get("custom_nome") or "").strip()
    folded = "".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if not unicodedata.combining(c))
    return (not folded, folded, str(record["record_id"]))


def sort_by_name(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(records, key=_name_sort_key)


def list_contactos(
    session: Session,
    *,
    entity_id: int,
    state: Optional[str] = None,
    department_names: Optional[frozenset[str]] = None,
) -> list[dict[str, Any]]:
    """department_names (minusculas): Condicao "Registos do departamento da funcao". So entram pessoas
    com vinculo ativo a um desses departamentos. None: sem restricao de departamento."""
    people = _people(session, entity_id)
    user_ids = _user_ids_by_member(session, [int(p.legacy_member_id) for p in people if p.legacy_member_id])
    admin_fields = _admin_fields(session, entity_id)
    rules = _quantity_rules(session, entity_id)
    departments = _departments_by_member(session, entity_id)
    if department_names is not None:
        people = [
            p for p in people
            if any(str(dept[0]).strip().casefold() in department_names for dept in departments.get(int(p.id), []))
        ]
    records = [
        _to_record(p, user_ids.get(int(p.legacy_member_id or 0)), admin_fields, rules, departments.get(int(p.id), []))
        for p in people
    ]
    if state is not None:
        records = [r for r in records if r["state"] == state]
    return sort_by_name(records)


def _find_member(session: Session, entity_id: int, record_id: Any) -> Optional[EntityMember]:
    clean = str(record_id or "").strip()
    if not clean.startswith(RECORD_ID_PREFIX) or not clean[len(RECORD_ID_PREFIX):].isdigit():
        return None
    member = session.scalar(
        select(EntityMember).where(
            EntityMember.entity_id == int(entity_id),
            EntityMember.id == int(clean[len(RECORD_ID_PREFIX):]),
            EntityMember.deleted_at.is_(None),
        )
    )
    if member is None or is_support_account_email(member.email):
        return None
    return member


def get_contacto(session: Session, *, entity_id: int, record_id: Any) -> Optional[dict[str, Any]]:
    member = _find_member(session, entity_id, record_id)
    if member is None:
        return None
    user_ids = _user_ids_by_member(session, [int(member.legacy_member_id)] if member.legacy_member_id else [])
    return _to_record(
        member,
        user_ids.get(int(member.legacy_member_id or 0)),
        _admin_fields(session, entity_id),
        _quantity_rules(session, entity_id),
        _departments_by_member(session, entity_id).get(int(member.id), []),
    )


def _department_pairs_from_json(raw: Any, keys: Optional[list[str]] = None) -> list[tuple[str, str]]:
    """Pares (departamento, cargo) = 1.o e 2.o campos da regra; os restantes sao da propria pessoa."""
    dept_key, role_key = (keys or ["custom_departamento", "custom_funcao"])[:2]
    try:
        items = json.loads(str(raw or "[]"))
    except (TypeError, ValueError):
        return []
    pairs: list[tuple[str, str]] = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict):
            pairs.append((str(item.get(dept_key) or ""), str(item.get(role_key) or "")))
    return pairs


def _save_positions_from_json(session: Session, rule: dict[str, Any], raw: Any, **kwargs: Any) -> None:
    """Cargos do departamento por linha; sem o campo configurado (ou Só leitura) nada muda."""
    positions_key = rule.get("positions_key")
    if not positions_key or rule.get("positions_read_only"):
        return
    dept_key, role_key = rule["repeated"][:2]
    try:
        items = json.loads(str(raw or "[]"))
    except (TypeError, ValueError):
        return
    save_member_positions(
        session,
        rows=[
            (str(item.get(dept_key) or ""), str(item.get(role_key) or ""), item.get(positions_key))
            for item in (items if isinstance(items, list) else [])
            if isinstance(item, dict)
        ],
        **kwargs,
    )


def update_contacto(
    session: Session,
    *,
    entity_id: int,
    record_id: Any,
    values: Any = None,
    state: Any = None,
    actor_entity_member_id: Optional[int] = None,
    can_manage_departments: bool = False,
) -> bool:
    """Grava so os campos do administrador e o Estado; os outros campos sao de Meus dados (ignorados)."""
    member = _find_member(session, entity_id, record_id)
    if member is None:
        return False
    fields = dict(member.profile_custom_fields or {})
    if isinstance(values, dict):
        for rule in _quantity_rules(session, entity_id):
            if rule["key"] not in values:
                continue
            if rule["key"] == DEPARTMENT_RULE_KEY:
                # Departamentos: tabela propria; so o lider de cada departamento altera (PermissionError).
                replace_member_departments(
                    session,
                    entity_id=entity_id,
                    entity_member_id=int(member.id),
                    pairs=_department_pairs_from_json(values.get(rule["key"]), rule["repeated"]),
                    actor_entity_member_id=actor_entity_member_id,
                    can_manage_all=can_manage_departments,
                )
                _save_positions_from_json(
                    session,
                    rule,
                    values.get(rule["key"]),
                    entity_id=entity_id,
                    entity_member_id=int(member.id),
                    actor_entity_member_id=actor_entity_member_id,
                    can_manage_all=can_manage_departments,
                )
                continue
            storage_key = MEMBRESIA_QUANTITY_PREFIX + rule["key"]
            clean_items = str(values.get(rule["key"]) or "").strip()
            if clean_items:
                fields[storage_key] = clean_items
            else:
                fields.pop(storage_key, None)
        for field_key, storage_key in _admin_fields(session, entity_id).items():
            clean = str(values.get(field_key) or "").strip()
            if clean:
                fields[storage_key] = clean
            else:
                fields.pop(storage_key, None)
    clean_state = str(state or "").strip().lower()
    if clean_state in {"ativo", "inativo"}:
        fields[STATE_STORAGE_KEY] = clean_state
    member.profile_custom_fields = fields
    session.flush()
    return True


def mark_contactos_readonly_fields(
    menu_setting: dict[str, Any], meu_perfil_fields: Any = None, levels: Any = None
) -> None:
    """Formulario de Contactos: so exibicao, exceto os campos que o perfil permite alterar e o Estado.

    Editaveis: os campos do administrador (os unicos que Contactos grava). levels (campo -> pode alterar)
    so os pode reduzir; None = sem restricao.
    """
    if not is_contactos_view(menu_setting.get("key")):
        return
    editable_base = admin_field_keys(menu_setting.get("process_additional_fields"), meu_perfil_fields)
    # Departamentos (tabela propria, gravada so pelo lider): campos da regra que nao sao Só leitura.
    for rule in menu_setting.get("process_quantity_fields") or []:
        if isinstance(rule, dict) and str(rule.get("key") or "").strip().lower() == DEPARTMENT_RULE_KEY:
            read_only = {str(key or "").strip().lower() for key in (rule.get("read_only_fields") or [])}
            editable_base += [
                clean
                for clean in (str(key or "").strip().lower() for key in (rule.get("repeated_field_keys") or []))
                if clean and clean not in read_only
            ]
    if levels is not None:
        editable_base = [field for field in editable_base if levels.get(field, False)]
    editable_keys = {*editable_base, STATUS_FIELD_KEY}
    for list_key in ("process_visible_field_rows", "process_field_options", "process_additional_fields"):
        items = menu_setting.get(list_key)
        if not isinstance(items, list):
            continue
        menu_setting[list_key] = [
            item
            if not isinstance(item, dict)
            or str(item.get("field_type") or "").lower() in {"header", "group"}
            or str(item.get("field_key") or item.get("key") or "").strip().lower() in editable_keys
            else {**item, "object_readonly": True}
            for item in items
        ]


DEPARTMENT_GROUP_KEY = "custom_dados_departamentais"  # Grupo "Dados departamentais" de Meus dados (espelhado em Contactos)


def hide_department_block_without_edit_v1(menu_setting: dict[str, Any], levels: Any) -> None:
    """Contactos: o bloco Dados departamentais so aparece a quem pode alterar algum dos seus campos.

    Quem so ve (ex.: Colaborador) nao recebe o bloco: retira a regra departamento_cargo, o grupo e os campos.
    levels None = sem restricao (Owner/administracao): nada muda.
    """
    if levels is None or not is_contactos_view(menu_setting.get("key")):
        return
    rules = menu_setting.get("process_quantity_fields") or []
    rule = next(
        (q for q in rules if isinstance(q, dict) and str(q.get("key") or "").strip().lower() == DEPARTMENT_RULE_KEY),
        None,
    )
    if rule is None:
        return
    rule_keys = {str(k or "").strip().lower() for k in (rule.get("repeated_field_keys") or [])}
    if any(levels.get(key, False) for key in rule_keys):
        return
    menu_setting["process_quantity_fields"] = [q for q in rules if q is not rule]
    for list_key in ("process_visible_field_rows", "process_field_options", "process_additional_fields"):
        items = menu_setting.get(list_key)
        if not isinstance(items, list):
            continue
        menu_setting[list_key] = [
            item
            for item in items
            if not (
                isinstance(item, dict)
                and (
                    str(item.get("field_key") or item.get("key") or "").strip().lower() in rule_keys
                    or str(item.get("field_group") or "").strip().lower() == DEPARTMENT_GROUP_KEY
                    or str(item.get("key") or "").strip().lower() == DEPARTMENT_GROUP_KEY
                )
            )
        ]


__all__ = [
    "COLUMN_FIELDS",
    "CONTACTOS_VIEW_MENU_KEY",
    "admin_field_keys",
    "admin_storage_key",
    "STATE_STORAGE_KEY",
    "get_contacto",
    "is_contactos_view",
    "list_contactos",
    "mark_contactos_readonly_fields",
    "hide_department_block_without_edit_v1",
    "update_contacto",
]
