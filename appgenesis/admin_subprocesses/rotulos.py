"""Rotulos dos subprocessos administrativos editaveis por entidade.

O registry tem o texto padrao. O que o administrador altera fica em
menu_config["rotulos_subprocessos"][<subprocesso>][<id>] do menu administrativo.
"""
from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from sqlalchemy import text

from .models import AdminSubprocessConfig

ROTULOS_KEY = "rotulos_subprocessos"
ROTULOS_MENU_KEY = "administrativo"
PROFILE_GROUP_KEY = "funcoes_administrativas"
ALL_ROLES_LABEL_KEY = "all_roles_label"


ALL_DEPARTMENTS_LABEL_KEY = "all_departments_label"
DEFAULT_ALL_ROLES_LABEL = ""
DEFAULT_ALL_DEPARTMENTS_LABEL = ""


def _own_label(rotulos: dict[str, Any], key: str, default: str) -> str:
    own = rotulos.get(PROFILE_GROUP_KEY)
    value = own.get(key) if isinstance(own, dict) else None
    clean = value.strip() if isinstance(value, str) else ""
    return clean or default


def all_roles_label(rotulos: dict[str, Any]) -> str:
    return _own_label(rotulos, ALL_ROLES_LABEL_KEY, DEFAULT_ALL_ROLES_LABEL)


def all_departments_label(rotulos: dict[str, Any]) -> str:
    return _own_label(rotulos, ALL_DEPARTMENTS_LABEL_KEY, DEFAULT_ALL_DEPARTMENTS_LABEL)


_TEXTOS_V1: tuple[str, ...] = (
    "label",
    "singular_label",
    "plural_label",
    "create_title",
    "edit_title",
    "active_title",
    "inactive_title",
    "empty_active_message",
    "empty_inactive_message",
)


def rotulos_padrao_v1(config: AdminSubprocessConfig) -> list[tuple[str, str]]:
    """(id, texto padrao) de tudo o que aparece no ecra."""
    items = [(name, getattr(config, name)) for name in _TEXTOS_V1]
    if config.key == PROFILE_GROUP_KEY:
        items.append((ALL_ROLES_LABEL_KEY, "Cargo sem restrição no departamento (vazio desativa)"))
    for campo in config.fields:
        items.append((f"field.{campo.key}", campo.label))
        items += [(f"option.{campo.key}.{value}", label) for value, label in campo.options]
    items += [(f"column.{column.key}", column.label) for column in config.columns]
    for action in config.actions:
        items.append((f"action.{action.key}", action.label))
        items.append((f"confirm.{action.key}", action.confirmation_message))
    return [(item_id, value) for item_id, value in items if value]


def apply_rotulos_v1(config: AdminSubprocessConfig, rotulos: dict[str, Any] | None) -> AdminSubprocessConfig:
    own = (rotulos or {}).get(config.key) if config else None
    if not isinstance(own, dict) or not own:
        return config

    def get(item_id: str, default: str) -> str:
        return str(own.get(item_id) or "").strip() or default

    return replace(
        config,
        **{name: get(name, getattr(config, name)) for name in _TEXTOS_V1},
        fields=tuple(
            replace(
                campo,
                label=get(f"field.{campo.key}", campo.label),
                options=tuple(
                    (value, get(f"option.{campo.key}.{value}", label)) for value, label in campo.options
                ),
            )
            for campo in config.fields
        ),
        columns=tuple(replace(c, label=get(f"column.{c.key}", c.label)) for c in config.columns),
        actions=tuple(
            replace(
                a,
                label=get(f"action.{a.key}", a.label),
                confirmation_message=get(f"confirm.{a.key}", a.confirmation_message),
            )
            for a in config.actions
        ),
    )


def rotulos_editor_v1(configs: Any, rotulos: dict[str, Any]) -> list[dict[str, Any]]:
    catalogo = []
    for config in configs:
        own = rotulos.get(config.key) or {}
        catalogo.append(
            {
                "key": config.key,
                "label": own.get("label") or config.label,
                "items": [
                    {"id": item_id, "padrao": padrao, "valor": own.get(item_id, "")}
                    for item_id, padrao in rotulos_padrao_v1(config)
                ],
            }
        )
    return catalogo


def parse_rotulos_form_v1(form: Any, configs: Any) -> dict[str, dict[str, str]]:
    """Campos rotulo::<subprocesso>::<id>; grava so o que difere do padrao (max. 160)."""
    result: dict[str, dict[str, str]] = {}
    for config in configs:
        for item_id, padrao in rotulos_padrao_v1(config):
            value = str(form.get(f"rotulo::{config.key}::{item_id}") or "").strip()[:160]
            if value and value != padrao:
                result.setdefault(config.key, {})[item_id] = value
    return result


def _load_menu_config_v1(session: Any, entity_id: int) -> dict[str, Any]:
    raw = session.execute(
        text(
            "SELECT menu_config FROM sidebar_menu_settings "
            "WHERE entity_id = :entity_id AND lower(trim(menu_key)) = :menu_key"
        ),
        {"entity_id": entity_id, "menu_key": ROTULOS_MENU_KEY},
    ).scalar_one_or_none()
    config = json.loads(raw) if isinstance(raw, str) and raw.strip() else raw
    return dict(config) if isinstance(config, dict) else {}


def load_rotulos_v1(session: Any, entity_id: int) -> dict[str, Any]:
    stored = _load_menu_config_v1(session, entity_id).get(ROTULOS_KEY)
    return stored if isinstance(stored, dict) else {}


def save_rotulos_v1(session: Any, entity_id: int, rotulos: dict[str, Any]) -> None:
    menu_config = _load_menu_config_v1(session, entity_id)
    menu_config[ROTULOS_KEY] = rotulos
    session.execute(
        text(
            "UPDATE sidebar_menu_settings SET menu_config = :menu_config "
            "WHERE entity_id = :entity_id AND lower(trim(menu_key)) = :menu_key"
        ),
        {
            "entity_id": entity_id,
            "menu_key": ROTULOS_MENU_KEY,
            "menu_config": json.dumps(menu_config, ensure_ascii=False),
        },
    )
