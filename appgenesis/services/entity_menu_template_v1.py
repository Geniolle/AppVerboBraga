from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

from appgenesis.config.settings import settings
from appgenesis.services.process_settings.normalizers import (
    MENU_CONFIG_SIDEBAR_SECTIONS_KEY,
    MENU_VISIBILITY_SCOPE_ALL,
    get_menu_visibility_scope_mode,
)

# Regra (Owner 1000): tudo o que o Owner cria com visibilidade Default (nem so Owner, nem so Legado)
# aparece em todas as entidades. Entidades novas recebem na criacao; entidades existentes recebem
# o que lhes falta. Nunca se sobrescreve uma linha ou secao que a entidade ja tem.
MENU_KEY_ADMINISTRATIVO_V1 = "administrativo"


# ###################################################################################
# (1) LER A ENTIDADE MODELO (Owner)
# ###################################################################################
def _model_entity_id(session: Any) -> int | None:
    model_id = session.execute(
        text("SELECT id FROM entities WHERE entity_number = :n"),
        {"n": settings.MODEL_ENTITY_NUMBER},
    ).scalar()
    return int(model_id) if model_id is not None else None


def _config(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}
    return {}


def is_default_visibility_v1(config: Any) -> bool:
    """Visibilidade Default: nem so Owner nem so Legado. Vale para menus e para seccoes (Sessoes)."""
    return get_menu_visibility_scope_mode(_config(config)) == MENU_VISIBILITY_SCOPE_ALL


def _default_model_rows(session: Any, model_id: int) -> list[dict[str, Any]]:
    rows = session.execute(
        text(
            "SELECT menu_key, menu_label, is_active, is_deleted, menu_config FROM sidebar_menu_settings "
            "WHERE entity_id = :e AND is_active = TRUE AND is_deleted = FALSE ORDER BY menu_key"
        ),
        {"e": model_id},
    ).mappings().all()
    return [dict(row) for row in rows if is_default_visibility_v1(row["menu_config"])]


# ###################################################################################
# (2) SECCOES (Sessoes) DENTRO DO MENU ADMINISTRATIVO
# ###################################################################################
def _missing_default_sections(model_config: dict[str, Any], target_config: dict[str, Any]) -> list[Any]:
    present = {
        str(section.get("key"))
        for section in target_config.get(MENU_CONFIG_SIDEBAR_SECTIONS_KEY) or []
        if isinstance(section, dict)
    }
    return [
        section
        for section in model_config.get(MENU_CONFIG_SIDEBAR_SECTIONS_KEY) or []
        if isinstance(section, dict)
        and str(section.get("key")) not in present
        and is_default_visibility_v1(section)
    ]


def _add_missing_sections(session: Any, new_entity_id: int, model_row: dict[str, Any], target_row: Any) -> int:
    model_config = _config(model_row["menu_config"])
    target_config = _config(target_row["menu_config"])
    missing = _missing_default_sections(model_config, target_config)
    if not missing:
        return 0
    target_config[MENU_CONFIG_SIDEBAR_SECTIONS_KEY] = [
        *(target_config.get(MENU_CONFIG_SIDEBAR_SECTIONS_KEY) or []),
        *missing,
    ]
    session.execute(
        text(
            "UPDATE sidebar_menu_settings SET menu_config = :c WHERE entity_id = :e AND menu_key = :k"
        ),
        {
            "c": json.dumps(target_config, ensure_ascii=False),
            "e": new_entity_id,
            "k": MENU_KEY_ADMINISTRATIVO_V1,
        },
    )
    return len(missing)


# ###################################################################################
# (3) COPIAR PARA UMA ENTIDADE (nova ou existente)
# ###################################################################################
def copy_menu_template_to_entity_v1(session: Any, new_entity_id: int) -> int:
    # Devolve o numero de linhas de menu copiadas mais as seccoes acrescentadas.
    model_id = _model_entity_id(session)
    if model_id is None or model_id == int(new_entity_id):
        return 0

    copied = 0
    for model_row in _default_model_rows(session, model_id):
        key = model_row["menu_key"]
        target_row = session.execute(
            text("SELECT menu_config FROM sidebar_menu_settings WHERE entity_id = :e AND menu_key = :k"),
            {"e": new_entity_id, "k": key},
        ).mappings().first()
        if target_row is None:
            session.execute(
                text(
                    "INSERT INTO sidebar_menu_settings (entity_id, menu_key, menu_label, is_active, is_deleted, menu_config) "
                    "VALUES (:e, :k, :label, :active, :deleted, :config)"
                ),
                {
                    "e": new_entity_id,
                    "k": key,
                    "label": model_row["menu_label"],
                    "active": model_row["is_active"],
                    "deleted": model_row["is_deleted"],
                    "config": model_row["menu_config"],
                },
            )
            copied += 1
        elif key == MENU_KEY_ADMINISTRATIVO_V1:
            copied += _add_missing_sections(session, new_entity_id, model_row, target_row)
    return copied


# ###################################################################################
# (4) ENTIDADES JA EXISTENTES (uso pontual, por script)
# ###################################################################################
def copy_default_to_all_entities_v1(session: Any) -> dict[int, int]:
    model_id = _model_entity_id(session)
    if model_id is None:
        return {}
    entity_ids = session.execute(
        text("SELECT id FROM entities WHERE id <> :m ORDER BY id"),
        {"m": model_id},
    ).scalars().all()
    return {int(entity_id): copy_menu_template_to_entity_v1(session, int(entity_id)) for entity_id in entity_ids}
