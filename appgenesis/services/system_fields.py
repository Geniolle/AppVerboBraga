"""Campos de sistema de um processo de lista: quem criou o registo e quando.

O valor nunca se grava em values_json: calcula-se de process_records na hora de mostrar, por isso vale
para registos antigos e ninguem o pode alterar. So ve quem tem o campo escrito no Objeto de um perfil.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from appgenesis.models import Member, User
from appgenesis.services.access_filter import granted_object_fields_v1
from appgenesis.services.session import get_entity_user_number

SYSTEM_FIELD_TYPES_V1 = frozenset({"createdby", "createdat"})
_FIELD_LISTS = ("process_visible_field_rows", "process_field_options", "process_additional_fields")


def _item_key(item: dict[str, Any]) -> str:
    return str(item.get("field_key") or item.get("key") or "").strip().lower()


def format_created_at_v1(raw_value: Any) -> str:
    try:
        moment = datetime.fromisoformat(str(raw_value or ""))
    except ValueError:
        return ""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(ZoneInfo("Europe/Lisbon")).strftime("%d/%m/%Y %H:%M")


def _creator_label(session: Any, entity_id: int, user_id: Any) -> str:
    if user_id is None:
        return ""
    row = session.execute(
        select(User.login_email, Member.full_name).join(Member, Member.id == User.member_id).where(User.id == user_id)
    ).first()
    if row is None:
        return ""
    number = get_entity_user_number(session, entity_id, row.login_email)
    return " - ".join(str(part) for part in (number, str(row.full_name or "").strip()) if part)


def apply_system_fields_v1(
    session: Any,
    sidebar_menu_settings: list[dict[str, Any]],
    history_map: dict[str, list[dict[str, Any]]],
    *,
    entity_id: int | None,
    user_id: int | None,
) -> None:
    """Para quem pode ver: texto so de leitura com o valor nos registos. Para os outros: o campo sai."""
    labels: dict[Any, str] = {}
    for setting in sidebar_menu_settings:
        if not isinstance(setting, dict):
            continue
        system_types = {
            _item_key(item): str(item.get("field_type") or "").lower()
            for list_key in _FIELD_LISTS
            for item in (setting.get(list_key) or [])
            if isinstance(item, dict) and str(item.get("field_type") or "").lower() in SYSTEM_FIELD_TYPES_V1
        }
        if not system_types:
            continue
        menu_key = str(setting.get("key") or "").strip().lower()
        granted = granted_object_fields_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key)
        for list_key in _FIELD_LISTS:
            items = setting.get(list_key)
            if not isinstance(items, list):
                continue
            # A configuracao (Definicoes, Perfil) continua a ver o campo com o tipo real.
            setting.setdefault("_objeto_full", {}).setdefault(list_key, list(items))
            setting[list_key] = [
                {**item, "field_type": "text", "object_readonly": True, "is_required": False, "size": None}
                if isinstance(item, dict) and _item_key(item) in system_types
                else item
                for item in items
                if not isinstance(item, dict) or _item_key(item) not in system_types or _item_key(item) in granted
            ]
        for row in history_map.get(menu_key) or []:
            values = dict(row.get("values") or {})
            for key, field_type in system_types.items():
                values.pop(key, None)
                if key not in granted or entity_id is None:
                    continue
                if field_type == "createdat":
                    values[key] = format_created_at_v1(row.get("created_at"))
                else:
                    creator = row.get("created_by_user_id")
                    if creator not in labels:
                        labels[creator] = _creator_label(session, entity_id, creator)
                    values[key] = labels[creator]
            row["values"] = values
            row["system_keys"] = list(system_types)  # a copia nao leva estes valores
