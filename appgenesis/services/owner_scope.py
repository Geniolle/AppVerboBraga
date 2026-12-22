"""Escopo Owner (entidade 1000): funcoes e perfis de sistema (SISTEMA Default) visiveis a todas as entidades.

O Owner administra o sistema todo. Os registos com visibility_scope_mode 'all' criados na entidade
Owner aparecem, so para leitura, em todas as outras entidades (como os menus Default).
"""

from __future__ import annotations

from appgenesis.services.request_cache import memo

from typing import Any

from sqlalchemy import text

OWNER_ENTITY_NUMBER_V1 = 1000


@memo("owner_entity_id_v1")
def owner_entity_id_v1(session: Any) -> int | None:
    value = session.execute(
        text("SELECT id FROM entities WHERE entity_number = :number ORDER BY id LIMIT 1"),
        {"number": OWNER_ENTITY_NUMBER_V1},
    ).scalar_one_or_none()
    return int(value) if value is not None else None
