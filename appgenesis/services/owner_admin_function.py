"""Funcao "Administrador (Owner)" por entidade (mesma logica da migracao owneradmin01).

Em cada entidade com Owners ativos (system_type 'owner' e vinculo member_entities 'active'),
garante a funcao 'administrador_owner' (marcador all_menus: todos os menus e acoes so dentro
dessa entidade; visibility_scope_mode 'owner', nao e herdada) atribuida a esses Owners.

Idempotente: se a funcao ja existe (key 'administrador_owner' ou item com all_menus), so
acrescenta Owners em falta e reativa-a; nunca remove atribuicoes. Sem as tabelas ou sem o menu
'administrativo', nao faz nada. A migracao duplica esta logica porque nao importa codigo da app.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import sqlalchemy as sa

FUNCTIONS_MENU_KEY = "administrativo"
FUNCTIONS_DATA_KEY = "authorization_functions"
OWNER_ADMIN_FUNCTION_KEY = "administrador_owner"
OWNER_ADMIN_FUNCTION_LABEL = "Administrador (Owner)"
_REQUIRED_TABLES = ("users", "member_entities", "entities", "entity_menu_data", "sidebar_menu_settings")


def _owner_users_by_entity(connection: Any) -> dict[int, list[int]]:
    rows = connection.execute(
        sa.text(
            """
            SELECT me.entity_id, u.id
            FROM users u
            JOIN member_entities me ON me.member_id = u.member_id
            JOIN entities e ON e.id = me.entity_id
            WHERE lower(trim(coalesce(u.system_type, ''))) = 'owner'
              AND me.status = 'active'
            ORDER BY me.entity_id, u.id
            """
        )
    ).fetchall()
    result: dict[int, list[int]] = {}
    for entity_id, user_id in rows:
        ids = result.setdefault(int(entity_id), [])
        if int(user_id) not in ids:
            ids.append(int(user_id))
    return result


def _load_items(connection: Any, entity_id: int) -> tuple[bool, list[dict]]:
    raw = connection.execute(
        sa.text(
            "SELECT data FROM entity_menu_data "
            "WHERE entity_id = :entity_id AND menu_key = :menu_key AND data_key = :data_key"
        ),
        {"entity_id": entity_id, "menu_key": FUNCTIONS_MENU_KEY, "data_key": FUNCTIONS_DATA_KEY},
    ).first()
    if raw is None:
        return False, []
    try:
        items = json.loads(raw[0] or "[]")
    except (TypeError, ValueError):
        items = []
    return True, [dict(item) for item in (items if isinstance(items, list) else []) if isinstance(item, dict)]


def _store_items(connection: Any, entity_id: int, items: list[dict], exists: bool) -> None:
    params = {
        "entity_id": entity_id,
        "menu_key": FUNCTIONS_MENU_KEY,
        "data_key": FUNCTIONS_DATA_KEY,
        "data": json.dumps(items, ensure_ascii=False),
    }
    sql = (
        "UPDATE entity_menu_data SET data = :data, updated_at = CURRENT_TIMESTAMP "
        "WHERE entity_id = :entity_id AND menu_key = :menu_key AND data_key = :data_key"
        if exists
        else "INSERT INTO entity_menu_data (entity_id, menu_key, data_key, data, updated_at) "
        "VALUES (:entity_id, :menu_key, :data_key, :data, CURRENT_TIMESTAMP)"
    )
    connection.execute(sa.text(sql), params)


def ensure_owner_admin_function_v1(connection: Any) -> int:
    """Garante a funcao em cada entidade com Owners ativos. Devolve o n.o de entidades tratadas."""
    if not set(_REQUIRED_TABLES) <= set(sa.inspect(connection).get_table_names()):
        return 0
    menu_exists = connection.execute(
        sa.text("SELECT 1 FROM sidebar_menu_settings WHERE lower(trim(menu_key)) = 'administrativo' LIMIT 1")
    ).first()
    if menu_exists is None:
        return 0

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    owners_by_entity = _owner_users_by_entity(connection)
    for entity_id, owner_ids in owners_by_entity.items():
        entity_number = connection.execute(
            sa.text("SELECT entity_number FROM entities WHERE id = :id"), {"id": entity_id}
        ).scalar()
        exists, items = _load_items(connection, entity_id)
        target = next((item for item in items if item.get("all_menus")), None) or next(
            (item for item in items if str(item.get("key") or "").lower() == OWNER_ADMIN_FUNCTION_KEY), None
        )
        if target is None:
            items.append(
                {
                    "key": OWNER_ADMIN_FUNCTION_KEY,
                    "label": OWNER_ADMIN_FUNCTION_LABEL,
                    "system_profile": "owner",
                    "visibility_scope_mode": "owner",
                    "status": "ativo",
                    "entity_number": "" if entity_number is None else str(entity_number),
                    "authorization_profiles": ["__all__"],
                    "all_menus": True,
                    "user_ids": sorted(owner_ids),
                    "created_at": now,
                }
            )
        else:
            current_ids = {int(value) for value in (target.get("user_ids") or []) if str(value).strip().isdigit()}
            target.update(
                {
                    "all_menus": True,
                    "status": "ativo",
                    "system_profile": "owner",
                    "visibility_scope_mode": "owner",
                    "authorization_profiles": target.get("authorization_profiles") or ["__all__"],
                    "user_ids": sorted(current_ids | set(owner_ids)),
                }
            )
        _store_items(connection, entity_id, items, exists)
    return len(owners_by_entity)


__all__ = ["OWNER_ADMIN_FUNCTION_KEY", "ensure_owner_admin_function_v1"]
