"""Registos vencidos passam a inativos.

O campo de data vive na configuração do menu (menu_config["expiry_date_field"]); sem campo
não há regra. O estado é calculado na leitura (nada se grava): mudar a data para o futuro
devolve o registo aos ativos. docs/specs/registos-vencidos-v1.md
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from appgenesis.models import SidebarMenuSetting

EXPIRY_FIELD_KEY = "expiry_date_field"


# ###################################################################################
# (1) REGRA
# ###################################################################################
def _today_v1() -> date:
    return datetime.now(ZoneInfo("Europe/Lisbon")).date()


def is_expired_v1(values: dict[str, Any], field_key: str) -> bool:
    """Vencido = data anterior a hoje. Sem campo, sem data ou data inválida nunca vence."""
    if not field_key:
        return False
    try:
        return date.fromisoformat(str((values or {}).get(field_key) or "").strip()[:10]) < _today_v1()
    except ValueError:
        return False


def _menu_row_v1(session: Any, menu_key: str) -> SidebarMenuSetting | None:
    clean_menu_key = str(menu_key or "").strip().lower()
    return session.execute(
        select(SidebarMenuSetting).where(func.lower(func.trim(SidebarMenuSetting.menu_key)) == clean_menu_key)
    ).scalar_one_or_none()


def expiry_field_for_menu_v1(session: Any, menu_key: str) -> str:
    row = _menu_row_v1(session, menu_key)
    if row is None:
        return ""
    try:
        return str(json.loads(row.menu_config or "{}").get(EXPIRY_FIELD_KEY) or "").strip().lower()
    except (json.JSONDecodeError, AttributeError):
        return ""


# ###################################################################################
# (2) GRAVAR A REGRA (Definições)
# ###################################################################################
def update_sidebar_menu_expiry_field_v1(session: Any, menu_key: str, raw_field: Any) -> tuple[bool, str]:
    """Grava ou remove (campo vazio) a regra de registos vencidos do menu."""
    row = _menu_row_v1(session, menu_key)
    if row is None:
        return False, "Menu não encontrado."
    try:
        menu_config = json.loads(row.menu_config or "{}")
    except json.JSONDecodeError:
        return False, "A configuração do menu está inválida."

    field_key = str(raw_field or "").strip().lower()
    date_fields = {
        str(field.get("key") or "").strip().lower()
        for field in menu_config.get("additional_fields") or []
        if isinstance(field, dict) and str(field.get("field_type") or "").strip().lower() == "date"
    }
    if field_key and field_key not in date_fields:
        return False, "Escolha um campo de data deste processo."
    if field_key:
        menu_config[EXPIRY_FIELD_KEY] = field_key
    else:
        menu_config.pop(EXPIRY_FIELD_KEY, None)

    row.menu_config = json.dumps(menu_config, ensure_ascii=False)
    session.commit()
    return True, ""
