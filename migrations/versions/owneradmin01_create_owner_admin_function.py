"""Cria a funcao "Administrador (Owner)" e atribui-a aos Owners atuais.

Passo 1 da regra "todo o acesso passa por funcao": antes de retirar a excecao do Owner
no codigo, cada Owner tem de ter uma funcao que lhe de todos os menus da sua entidade.

- Uma funcao por entidade onde existe um utilizador Owner com vinculo ativo, guardada nos
  dados dessa entidade (entity_menu_data, menu 'administrativo', chave 'authorization_functions').
- Marcador all_menus=True: todos os menus da entidade, com todas as acoes. So dentro da
  propria entidade (visibility_scope_mode 'owner': nao e herdada pelas outras entidades).
- Atribuida (user_ids) aos Owners com vinculo ativo nessa entidade.
- Idempotente: se a funcao ja existe, so acrescenta Owners em falta e reativa-a.
- Sem menu Administrativo no BD (ex.: BD vazio do CI), nao faz nada.

Revision ID: owneradmin01
Revises: entmenudata01
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "owneradmin01"
down_revision = "entmenudata01"
branch_labels = None
depends_on = None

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


def upgrade() -> None:
    bind = op.get_bind()
    for table in ("users", "member_entities", "entities", "entity_menu_data", "sidebar_menu_settings"):
        if not _has_table(bind, table):
            return
    menu_exists = bind.execute(
        sa.text("SELECT 1 FROM sidebar_menu_settings WHERE lower(trim(menu_key)) = 'administrativo' LIMIT 1")
    ).fetchone()
    if menu_exists is None:
        return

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


def downgrade() -> None:
    # Retira so a funcao criada por esta migracao; as restantes funcoes ficam intactas.
    bind = op.get_bind()
    if not _has_table(bind, "entity_menu_data"):
        return
    rows = bind.execute(
        sa.text("SELECT entity_id FROM entity_menu_data WHERE menu_key = :m AND data_key = :d"),
        {"m": FUNCTIONS_MENU_KEY, "d": FUNCTIONS_DATA_KEY},
    ).fetchall()
    for (entity_id,) in rows:
        _exists, items = _load_items(bind, int(entity_id))
        kept = [item for item in items if str(item.get("key") or "").lower() != OWNER_ADMIN_FUNCTION_KEY]
        if len(kept) != len(items):
            _store_items(bind, int(entity_id), kept, True)
