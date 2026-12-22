"""Dados inseridos por cada entidade dentro de um menu (perfis e funcoes de autorizacao).

Os menus (sidebar_menu_settings) sao compartilhados: uma linha por menu_key, da entidade 1000.
O que cada entidade cadastra fica em entity_menu_data, uma linha por (entidade, menu, chave),
para que uma entidade nunca grave por cima dos dados de outra.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import bindparam, text

from appgenesis.services.request_cache import clear_request_cache, memo

ENTITY_MENU_DATA_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS entity_menu_data (
    entity_id INTEGER NOT NULL,
    menu_key VARCHAR(80) NOT NULL,
    data_key VARCHAR(80) NOT NULL,
    data TEXT,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (entity_id, menu_key, data_key)
)
"""


@memo("get_entity_menu_data_pair")
def get_entity_menu_data_pair(
    session: Any,
    entity_ids: list[int],
    menu_key: str,
    data_key: str,
    default: Any = None,
) -> dict[int, Any]:
    """Lê a mesma chave para várias entidades numa só consulta (ex.: entidade ativa + owner)."""
    ids = sorted({int(item) for item in entity_ids})
    if not ids:
        return {}
    rows = session.execute(
        text(
            """
            SELECT entity_id, data
            FROM entity_menu_data
            WHERE entity_id IN :entity_ids
              AND menu_key = :menu_key
              AND data_key = :data_key
            """
        ).bindparams(bindparam("entity_ids", expanding=True)),
        {"entity_ids": ids, "menu_key": menu_key, "data_key": data_key},
    ).all()
    found: dict[int, Any] = {}
    for row in rows:
        try:
            found[int(row.entity_id)] = json.loads(row.data)
        except (TypeError, ValueError):
            found[int(row.entity_id)] = default
    return {entity_id: found.get(entity_id, default) for entity_id in ids}


@memo("get_entity_menu_data")
def get_entity_menu_data(
    session: Any,
    entity_id: int,
    menu_key: str,
    data_key: str,
    default: Any = None,
) -> Any:
    raw_value = session.execute(
        text(
            """
            SELECT data
            FROM entity_menu_data
            WHERE entity_id = :entity_id
              AND menu_key = :menu_key
              AND data_key = :data_key
            """
        ),
        {"entity_id": entity_id, "menu_key": menu_key, "data_key": data_key},
    ).scalar_one_or_none()
    if raw_value is None:
        return default
    try:
        return json.loads(raw_value)
    except (TypeError, ValueError):
        return default


def set_entity_menu_data(
    session: Any,
    entity_id: int,
    menu_key: str,
    data_key: str,
    value: Any,
) -> None:
    # Escrita: leituras memorizadas neste pedido ficam desatualizadas.
    clear_request_cache()
    session.execute(
        text(
            """
            INSERT INTO entity_menu_data (entity_id, menu_key, data_key, data, updated_at)
            VALUES (:entity_id, :menu_key, :data_key, :data, CURRENT_TIMESTAMP)
            ON CONFLICT (entity_id, menu_key, data_key)
            DO UPDATE SET data = EXCLUDED.data, updated_at = CURRENT_TIMESTAMP
            """
        ),
        {
            "entity_id": entity_id,
            "menu_key": menu_key,
            "data_key": data_key,
            "data": json.dumps(value, ensure_ascii=False),
        },
    )
