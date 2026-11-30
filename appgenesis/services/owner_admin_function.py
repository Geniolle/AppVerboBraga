"""Funcao "Administrador (Owner)": todos os menus da entidade, atribuida aos Owners ativos.

Mesma regra da migracao owneradmin01, reutilizavel depois dela (seed do CI e
scripts/criar_funcao_administrador_owner_v1.py, ex.: quando ha um Owner novo).
O acesso passa sempre por funcao: um Owner sem esta funcao nao ve menus.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import sqlalchemy as sa

FUNCTIONS_MENU_KEY = "administrativo"
FUNCTIONS_DATA_KEY = "authorization_functions"
OWNER_ADMIN_FUNCTION_KEY = "administrador_owner"
OWNER_ADMIN_FUNCTION_LABEL = "Administrador (Owner)"


def _has_table(bind: sa.Connection, table_name: str) -> bool:
    return table_name in set(sa.inspect(bind).get_table_names())


def _owner_users_by_entity(bind: sa.Connection) -> dict[int, list[int]]:
    rows = bind.execute(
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


def _load_items(bind: sa.Connection, entity_id: int) -> tuple[bool, list[dict]]:
    raw = bind.execute(
        sa.text(
            """
            SELECT data FROM entity_menu_data
            WHERE entity_id = :entity_id AND menu_key = :menu_key AND data_key = :data_key
            """
        ),
        {"entity_id": entity_id, "menu_key": FUNCTIONS_MENU_KEY, "data_key": FUNCTIONS_DATA_KEY},
    ).scalar()
    if raw is None:
        return False, []
    try:
        items = json.loads(raw)
    except (TypeError, ValueError):
        items = []
    return True, [dict(item) for item in (items or []) if isinstance(item, dict)]


def _store_items(bind: sa.Connection, entity_id: int, items: list[dict], exists: bool) -> None:
    params = {
        "entity_id": entity_id,
        "menu_key": FUNCTIONS_MENU_KEY,
        "data_key": FUNCTIONS_DATA_KEY,
        "data": json.dumps(items, ensure_ascii=False),
    }
    if exists:
        bind.execute(
            sa.text(
                """
                UPDATE entity_menu_data SET data = :data, updated_at = CURRENT_TIMESTAMP
                WHERE entity_id = :entity_id AND menu_key = :menu_key AND data_key = :data_key
                """
            ),
            params,
        )
    else:
        bind.execute(
            sa.text(
                """
                INSERT INTO entity_menu_data (entity_id, menu_key, data_key, data, updated_at)
                VALUES (:entity_id, :menu_key, :data_key, :data, CURRENT_TIMESTAMP)
                """
            ),
            params,
        )


def ensure_owner_admin_function_v1(bind: sa.Connection) -> int:
    """Cria/atualiza a funcao em cada entidade com Owners ativos. Devolve o n.o de entidades tocadas."""
    for table in ("users", "member_entities", "entities", "entity_menu_data", "sidebar_menu_settings"):
        if not _has_table(bind, table):
            return 0
    menu_exists = bind.execute(
        sa.text("SELECT 1 FROM sidebar_menu_settings WHERE lower(trim(menu_key)) = 'administrativo' LIMIT 1")
    ).fetchone()
    if menu_exists is None:
        return 0

    touched = 0
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    for entity_id, owner_ids in _owner_users_by_entity(bind).items():
        entity_number = bind.execute(
            sa.text("SELECT entity_number FROM entities WHERE id = :id"), {"id": entity_id}
        ).scalar()
        exists, items = _load_items(bind, entity_id)
        target = next((item for item in items if item.get("all_menus")), None)
        if target is None:
            target = next(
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
                    # O acesso vem do marcador all_menus; "Todos os perfis" mantem o registo
                    # valido no formulario de Funcoes (que exige pelo menos um perfil).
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
        _store_items(bind, entity_id, items, exists)
        touched += 1
    return touched


__all__ = ["OWNER_ADMIN_FUNCTION_KEY", "ensure_owner_admin_function_v1"]
