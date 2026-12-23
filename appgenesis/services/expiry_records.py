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
from appgenesis.services.process_settings.normalizers import (
    active_owner_entity_id_v1,
    menu_request_entity_id_v1,
    menu_row_entity_id_v1,
)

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


def _menu_configs_v1(session: Any, menu_key: str) -> list[tuple[SidebarMenuSetting, dict[str, Any]]]:
    """Todas as linhas do menu (pode haver mais de uma por chave) com a configuração válida."""
    clean_menu_key = str(menu_key or "").strip().lower()
    rows = session.scalars(
        select(SidebarMenuSetting)
        .where(func.lower(func.trim(SidebarMenuSetting.menu_key)) == clean_menu_key)
        .order_by(SidebarMenuSetting.id)
    ).all()
    result = []
    for row in rows:
        try:
            config = json.loads(row.menu_config or "{}")
        except json.JSONDecodeError:
            continue
        if isinstance(config, dict):
            result.append((row, config))
    return result


def expiry_field_for_menu_v1(session: Any, menu_key: str) -> str:
    for _row, config in _menu_configs_v1(session, menu_key):
        field_key = str(config.get(EXPIRY_FIELD_KEY) or "").strip().lower()
        if field_key:
            return field_key
    return ""


# ###################################################################################
# (2) GRAVAR A REGRA (Definições)
# ###################################################################################
def _date_field_keys_v1(config: dict[str, Any]) -> set[str]:
    return {
        str(field.get("key") or "").strip().lower()
        for field in config.get("additional_fields") or []
        if isinstance(field, dict) and str(field.get("field_type") or "").strip().lower() == "date"
    }


def update_sidebar_menu_expiry_field_v1(session: Any, menu_key: str, raw_field: Any) -> tuple[bool, str]:
    """Grava ou remove (campo vazio) a regra de registos vencidos em todas as linhas do menu."""
    rows = _menu_configs_v1(session, menu_key)
    entity_id = menu_request_entity_id_v1()
    if entity_id is not None and active_owner_entity_id_v1(session) not in (None, entity_id):
        # So a Owner grava em todas as linhas; a entidade grava na do menu que criou.
        row_entity_id = menu_row_entity_id_v1(session, menu_key, local_fields=False)
        rows = [(row, config) for row, config in rows if row.entity_id == row_entity_id]
    if not rows:
        return False, "Menu não encontrado."
    field_key = str(raw_field or "").strip().lower()
    if field_key and not any(field_key in _date_field_keys_v1(config) for _row, config in rows):
        return False, "Escolha um campo de data deste processo."
    for row, config in rows:
        if field_key and field_key in _date_field_keys_v1(config):
            config[EXPIRY_FIELD_KEY] = field_key
        else:
            config.pop(EXPIRY_FIELD_KEY, None)
        row.menu_config = json.dumps(config, ensure_ascii=False)
    session.commit()
    return True, ""
