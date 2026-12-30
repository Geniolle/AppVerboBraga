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
# Opcional: enquanto nao vence, o registo elimina-se mesmo ativo (sem ela, so inativos).
DELETE_ACTIVE_KEY = "expiry_delete_active"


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


def deletable_while_active_v1(menu_config: Any, values: dict[str, Any]) -> bool:
    """Menu com a opção ligada e registo com data igual ou posterior a hoje."""
    config = menu_config if isinstance(menu_config, dict) else {}
    field_key = str(config.get(EXPIRY_FIELD_KEY) or "").strip().lower()
    if not field_key or config.get(DELETE_ACTIVE_KEY) is not True:
        return False
    try:
        return date.fromisoformat(str((values or {}).get(field_key) or "").strip()[:10]) >= _today_v1()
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


def update_sidebar_menu_expiry_field_v1(
    session: Any, menu_key: str, raw_field: Any, delete_active: bool = False
) -> tuple[bool, str]:
    """Grava ou remove (campo vazio) a regra de registos vencidos em todas as linhas do menu."""
    rows = _menu_configs_v1(session, menu_key)
    if not rows:
        return False, "Menu não encontrado."
    field_key = str(raw_field or "").strip().lower()
    if field_key and not any(field_key in _date_field_keys_v1(config) for _row, config in rows):
        return False, "Escolha um campo de data deste processo."
    for row, config in rows:
        config.pop(DELETE_ACTIVE_KEY, None)
        if field_key and field_key in _date_field_keys_v1(config):
            config[EXPIRY_FIELD_KEY] = field_key
            if delete_active:
                config[DELETE_ACTIVE_KEY] = True
        else:
            config.pop(EXPIRY_FIELD_KEY, None)
        row.menu_config = json.dumps(config, ensure_ascii=False)
    session.commit()
    return True, ""
