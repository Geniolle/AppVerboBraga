"""Contactos (menu membresia): view das pessoas da entidade sobre Meus dados.

Fonte unica: entity_members. Os dados pessoais vem de Meus dados (colunas da pessoa e
profile_custom_fields com as mesmas chaves custom_*). So o administrador grava aqui, e apenas
Departamento, Funcao e Estado (chaves contactos__*, que Meus dados nao mostra nem apaga).
Nao se criam pessoas em Contactos: entram por conta ou convite.
"""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import User
from appgenesis.models.entity_scoped import EntityMember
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
# Campos do administrador: so existem em Contactos. Prefixo fora de custom_ para a limpeza de Meus dados nao os apagar.
ADMIN_FIELDS = {
    "custom_departamento": "contactos__departamento",
    "custom_funcao": "contactos__funcao",
}
STATUS_FIELD_KEY = "custom_estado"
STATE_STORAGE_KEY = "contactos__estado"
MEU_PERFIL_QUANTITY_PREFIX = "quantity__meu_perfil__"
EDITABLE_FIELD_KEYS = frozenset({*ADMIN_FIELDS, STATUS_FIELD_KEY})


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


def _to_record(member: EntityMember, user_id: Optional[int]) -> dict[str, Any]:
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
    for field_key, storage_key in ADMIN_FIELDS.items():
        if str(fields.get(storage_key) or "").strip():
            values[field_key] = str(fields[storage_key])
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


def list_contactos(session: Session, *, entity_id: int, state: Optional[str] = None) -> list[dict[str, Any]]:
    people = _people(session, entity_id)
    user_ids = _user_ids_by_member(session, [int(p.legacy_member_id) for p in people if p.legacy_member_id])
    records = [_to_record(p, user_ids.get(int(p.legacy_member_id or 0))) for p in people]
    if state is not None:
        records = [r for r in records if r["state"] == state]
    return records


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
    return _to_record(member, user_ids.get(int(member.legacy_member_id or 0)))


def update_contacto(
    session: Session, *, entity_id: int, record_id: Any, values: Any = None, state: Any = None
) -> bool:
    """Grava so Departamento, Funcao e Estado; os outros campos sao de Meus dados (ignorados)."""
    member = _find_member(session, entity_id, record_id)
    if member is None:
        return False
    fields = dict(member.profile_custom_fields or {})
    if isinstance(values, dict):
        for field_key, storage_key in ADMIN_FIELDS.items():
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


def mark_contactos_readonly_fields(menu_setting: dict[str, Any]) -> None:
    """Formulario de Contactos: tudo so de exibicao, exceto Departamento, Funcao e Estado."""
    if not is_contactos_view(menu_setting.get("key")):
        return
    for list_key in ("process_visible_field_rows", "process_field_options", "process_additional_fields"):
        items = menu_setting.get(list_key)
        if not isinstance(items, list):
            continue
        menu_setting[list_key] = [
            item
            if not isinstance(item, dict)
            or str(item.get("field_type") or "").lower() in {"header", "group"}
            or str(item.get("field_key") or item.get("key") or "").strip().lower() in EDITABLE_FIELD_KEYS
            else {**item, "object_readonly": True}
            for item in items
        ]


__all__ = [
    "ADMIN_FIELDS",
    "COLUMN_FIELDS",
    "CONTACTOS_VIEW_MENU_KEY",
    "EDITABLE_FIELD_KEYS",
    "STATE_STORAGE_KEY",
    "get_contacto",
    "is_contactos_view",
    "list_contactos",
    "mark_contactos_readonly_fields",
    "update_contacto",
]
