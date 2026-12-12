from __future__ import annotations

from typing import Any

from sqlalchemy import text

from appgenesis.config.settings import settings
from appgenesis.services.process_settings.normalizers import SIDEBAR_MENU_DEFAULTS

# Menus de sistema que uma entidade nova herda da entidade modelo (configuracao, nao dados).
TEMPLATE_MENU_KEYS_V1: tuple[str, ...] = (
    *(str(item["key"]) for item in SIDEBAR_MENU_DEFAULTS),
    "servicos_e_suporte",
)


def copy_menu_template_to_entity_v1(session: Any, new_entity_id: int) -> int:
    # Copia linhas de menu da entidade modelo (MODEL_ENTITY_NUMBER) para a entidade nova.
    # Nunca sobrescreve linha existente. Devolve o numero de linhas copiadas.
    model_id = session.execute(
        text("SELECT id FROM entities WHERE entity_number = :n"),
        {"n": settings.MODEL_ENTITY_NUMBER},
    ).scalar()
    if model_id is None or int(model_id) == int(new_entity_id):
        return 0

    copied = 0
    for menu_key in TEMPLATE_MENU_KEYS_V1:
        model_row = session.execute(
            text(
                "SELECT menu_label, is_active, is_deleted, menu_config FROM sidebar_menu_settings "
                "WHERE entity_id = :e AND menu_key = :k"
            ),
            {"e": model_id, "k": menu_key},
        ).mappings().first()
        if model_row is None:
            continue
        exists = session.execute(
            text("SELECT 1 FROM sidebar_menu_settings WHERE entity_id = :e AND menu_key = :k"),
            {"e": new_entity_id, "k": menu_key},
        ).first()
        if exists is not None:
            continue
        session.execute(
            text(
                "INSERT INTO sidebar_menu_settings (entity_id, menu_key, menu_label, is_active, is_deleted, menu_config) "
                "VALUES (:e, :k, :label, :active, :deleted, :config)"
            ),
            {
                "e": new_entity_id,
                "k": menu_key,
                "label": model_row["menu_label"],
                "active": model_row["is_active"],
                "deleted": model_row["is_deleted"],
                "config": model_row["menu_config"],
            },
        )
        copied += 1
    return copied
