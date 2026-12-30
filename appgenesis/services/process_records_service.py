"""Registos de processos de lista (ex.: Agenda), partilhados por entidade.

Multi-tenant: todas as operacoes exigem entity_id e filtram por ele. Um registo de uma
entidade nunca e lido ou alterado a partir de outra entidade.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models.process_record import ProcessRecord
from appgenesis.services import contactos_view, equipa_view
from appgenesis.services.expiry_records import expiry_field_for_menu_v1, is_expired_v1

# Processos de lista cujos registos ficam na tabela process_records (partilhados por entidade).
ENTITY_RECORD_MENU_KEYS = frozenset({"agenda", "musicas", "membresia", "app_reporte", "ensaio", "ausencias", "equipa"})

# Opcao do menu (menu_config): registos partilhados pela entidade. Quem ve cada um decide-se no perfil (Condicao).
SHARED_RECORDS_CONFIG_KEY = "shared_records"

STATE_ACTIVE = "ativo"
STATE_INACTIVE = "inativo"
_VALID_STATES = {STATE_ACTIVE, STATE_INACTIVE}


def uses_entity_records_v1(menu_key: Any, menu_config: Any) -> bool:
    """True se os registos do menu ficam em process_records (menus antigos da lista ou opcao do menu)."""
    return str(menu_key or "").strip().lower() in ENTITY_RECORD_MENU_KEYS or (
        isinstance(menu_config, dict) and menu_config.get(SHARED_RECORDS_CONFIG_KEY) is True
    )


def _require_entity_id(entity_id: Any) -> int:
    try:
        clean_entity_id = int(entity_id)
    except (TypeError, ValueError) as error:
        raise ValueError("entity_id obrigatorio para registos de processo") from error
    if clean_entity_id <= 0:
        raise ValueError("entity_id obrigatorio para registos de processo")
    return clean_entity_id


def _normalize_menu_key(menu_key: Any) -> str:
    clean_key = str(menu_key or "").strip().lower()
    if not clean_key:
        raise ValueError("menu_key obrigatorio para registos de processo")
    return clean_key


def _normalize_values(raw_values: Any) -> dict[str, str]:
    if not isinstance(raw_values, dict):
        return {}
    clean_values: dict[str, str] = {}
    for raw_key, raw_value in raw_values.items():
        clean_key = str(raw_key or "").strip().lower()
        if not clean_key:
            continue
        clean_value = str(raw_value if raw_value is not None else "").strip()
        if clean_value:
            clean_values[clean_key] = clean_value
    return clean_values


def _normalize_state(raw_state: Any) -> str:
    clean_state = str(raw_state or STATE_ACTIVE).strip().lower()
    if clean_state not in _VALID_STATES:
        raise ValueError("estado de registo invalido")
    return clean_state


def _to_dict(row: ProcessRecord, expiry_field: str = "") -> dict[str, Any]:
    try:
        values = json.loads(row.values_json or "{}")
    except json.JSONDecodeError:
        values = {}
    created_at = row.created_at.isoformat() if row.created_at else ""
    values = values if isinstance(values, dict) else {}
    # Vencido conta como inativo sem gravar: mudar a data devolve-o aos ativos.
    expired = is_expired_v1(values, expiry_field)
    return {
        "record_id": row.record_id,
        "created_at": created_at,
        "section_key": row.section_key or "",
        "state": STATE_INACTIVE if expired else row.state or STATE_ACTIVE,
        "expired": expired,
        "created_by_user_id": row.created_by_user_id,
        "values": values,
    }


class EmptyRecordError(ValueError):
    """Registo sem nenhum valor: a mensagem e para mostrar a quem grava."""


def list_process_records(
    session: Session,
    *,
    entity_id: Any,
    menu_key: Any,
    state: Optional[str] = None,
    viewer_user_id: Optional[int] = None,
) -> list[dict[str, Any]]:
    """viewer_user_id: quem está a ver; a Equipa só lista os liderados dele (sem ele, nada)."""
    clean_entity_id = _require_entity_id(entity_id)
    clean_menu_key = _normalize_menu_key(menu_key)
    if contactos_view.is_contactos_view(clean_menu_key):
        # Condicao "Registos do departamento da funcao" aplica-se a Contactos aqui (pessoas do departamento).
        from appgenesis.services.access_filter import department_scope_v1, record_scope_for_menu_v1
        from appgenesis.services.department_record_scope import DEPARTMENT_RECORD_SCOPE_V1

        department_names = None
        if viewer_user_id is not None and record_scope_for_menu_v1(
            session, entity_id=clean_entity_id, user_id=viewer_user_id, menu_key=clean_menu_key
        ) == DEPARTMENT_RECORD_SCOPE_V1:
            department_names = department_scope_v1(
                session, entity_id=clean_entity_id, user_id=viewer_user_id, menu_key=clean_menu_key
            )[0]
        return contactos_view.list_contactos(
            session,
            entity_id=clean_entity_id,
            state=_normalize_state(state) if state is not None else None,
            department_names=department_names,
        )
    if equipa_view.is_equipa_view(clean_menu_key):
        team = equipa_view.list_team(session, entity_id=clean_entity_id, viewer_user_id=viewer_user_id)
        return team if state is None or _normalize_state(state) == STATE_ACTIVE else []
    statement = (
        select(ProcessRecord)
        .where(ProcessRecord.entity_id == clean_entity_id)
        .where(ProcessRecord.menu_key == clean_menu_key)
        .order_by(ProcessRecord.created_at.desc(), ProcessRecord.id.desc())
    )
    wanted = _normalize_state(state) if state is not None else None
    expiry_field = expiry_field_for_menu_v1(session, clean_menu_key)
    records = [_to_dict(row, expiry_field) for row in session.execute(statement).scalars().all()]
    return records if wanted is None else [record for record in records if record["state"] == wanted]


def get_process_record(
    session: Session,
    *,
    entity_id: Any,
    menu_key: Any,
    record_id: Any,
    viewer_user_id: Optional[int] = None,
) -> Optional[dict[str, Any]]:
    if equipa_view.is_equipa_view(menu_key):
        return equipa_view.get_team_member(
            session, entity_id=_require_entity_id(entity_id), viewer_user_id=viewer_user_id, record_id=record_id
        )
    if contactos_view.is_contactos_view(menu_key):
        return contactos_view.get_contacto(session, entity_id=_require_entity_id(entity_id), record_id=record_id)
    row = _find_row(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
    return _to_dict(row, expiry_field_for_menu_v1(session, _normalize_menu_key(menu_key))) if row is not None else None


def create_process_record(
    session: Session,
    *,
    entity_id: Any,
    menu_key: Any,
    values: Any,
    section_key: str = "",
    state: Any = STATE_ACTIVE,
    created_by_user_id: Optional[int] = None,
) -> str:
    clean_entity_id = _require_entity_id(entity_id)
    clean_menu_key = _normalize_menu_key(menu_key)
    if contactos_view.is_contactos_view(clean_menu_key):
        raise ValueError("Contactos e so de exibicao: as pessoas entram por conta ou convite")
    if equipa_view.is_equipa_view(clean_menu_key):
        raise ValueError("Equipa: as pessoas entram no departamento em Contactos")
    clean_values = _normalize_values(values)
    if not clean_values:
        raise EmptyRecordError("Preencha pelo menos um campo.")
    now = datetime.now(timezone.utc)
    record_id = uuid.uuid4().hex
    session.add(
        ProcessRecord(
            entity_id=clean_entity_id,
            menu_key=clean_menu_key,
            record_id=record_id,
            section_key=str(section_key or "").strip().lower(),
            state=_normalize_state(state),
            values_json=json.dumps(clean_values, ensure_ascii=False),
            created_by_user_id=created_by_user_id,
            created_at=now,
            updated_at=now,
        )
    )
    session.flush()
    return record_id


def update_process_record(
    session: Session,
    *,
    entity_id: Any,
    menu_key: Any,
    record_id: Any,
    values: Any = None,
    state: Any = None,
    actor_entity_member_id: Any = None,
    can_manage_departments: bool = False,
) -> bool:
    if contactos_view.is_contactos_view(menu_key):
        return contactos_view.update_contacto(
            session, entity_id=_require_entity_id(entity_id), record_id=record_id, values=values,
            state=_normalize_state(state) if state is not None else None,
            actor_entity_member_id=int(actor_entity_member_id) if actor_entity_member_id is not None else None,
            can_manage_departments=can_manage_departments,
        )
    row = _find_row(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
    if row is None:
        return False
    if values is not None:
        clean_values = _normalize_values(values)
        if not clean_values:
            raise EmptyRecordError("Preencha pelo menos um campo.")
        row.values_json = json.dumps(clean_values, ensure_ascii=False)
    if state is not None:
        row.state = _normalize_state(state)
    row.updated_at = datetime.now(timezone.utc)
    session.flush()
    return True


def delete_process_record(
    session: Session, *, entity_id: Any, menu_key: Any, record_id: Any, allow_active: bool = False
) -> bool:
    """Eliminar de vez um registo inativo. Ativos nao se eliminam, salvo allow_active (deletable_while_active_v1)."""
    row = _find_row(session, entity_id=entity_id, menu_key=menu_key, record_id=record_id)
    if row is None:
        return False
    if not allow_active and _to_dict(row, expiry_field_for_menu_v1(session, row.menu_key))["state"] != STATE_INACTIVE:
        return False
    session.delete(row)
    session.flush()
    return True


def _find_row(session: Session, *, entity_id: Any, menu_key: Any, record_id: Any) -> Optional[ProcessRecord]:
    clean_entity_id = _require_entity_id(entity_id)
    clean_menu_key = _normalize_menu_key(menu_key)
    clean_record_id = str(record_id or "").strip()
    if not clean_record_id:
        return None
    return session.execute(
        select(ProcessRecord)
        .where(ProcessRecord.entity_id == clean_entity_id)
        .where(ProcessRecord.menu_key == clean_menu_key)
        .where(ProcessRecord.record_id == clean_record_id)
    ).scalars().first()


__all__ = [
    "EmptyRecordError",
    "ENTITY_RECORD_MENU_KEYS",
    "SHARED_RECORDS_CONFIG_KEY",
    "uses_entity_records_v1",
    "STATE_ACTIVE",
    "STATE_INACTIVE",
    "create_process_record",
    "delete_process_record",
    "get_process_record",
    "list_process_records",
    "update_process_record",
]
