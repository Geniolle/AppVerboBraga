"""Campos ocultos por funcao: regras guardadas na funcao (Administrativo > Funcoes), so para quem tem a funcao."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from appgenesis.admin_subprocesses.registry import FUNCTIONS_ADMIN_CONFIG
from appgenesis.admin_subprocesses.repositories.functions_repository import FunctionsAdminRepository
from appgenesis.services.access_filter import effective_functions_v1
from appgenesis.services.profile import SUBSEQUENT_EFFECT_HIDE


def function_hide_rules_by_menu_v1(
    session: Session,
    *,
    entity_id: int | None,
    user_id: int | None,
) -> dict[str, list[dict[str, Any]]]:
    """Regras "ocultar" das funcoes do utilizador, agrupadas por processo (formato de Campos subsequentes)."""
    if entity_id is None or user_id is None:
        return {}
    functions = FunctionsAdminRepository(FUNCTIONS_ADMIN_CONFIG).list_rows(
        session, context={"entity_id": entity_id}
    )
    by_menu: dict[str, list[dict[str, Any]]] = {}
    for function_row in effective_functions_v1(
        session, functions, entity_id=entity_id, user_id=user_id, user_system_type=""
    ):
        for index, raw_rule in enumerate(function_row.get("hidden_field_rules") or []):
            menu_key = str(raw_rule.get("menu_key") or "").strip().lower()
            by_menu.setdefault(menu_key, []).append(
                {
                    "key": f"fn_{function_row.get('key')}_{index}",
                    "trigger_field": raw_rule.get("trigger_field_key"),
                    "trigger_field_key": raw_rule.get("trigger_field_key"),
                    "field_key": raw_rule.get("field_key"),
                    "operator": raw_rule.get("operator") or "equals",
                    "trigger_value": raw_rule.get("trigger_value") or "",
                    "effect": SUBSEQUENT_EFFECT_HIDE,
                }
            )
    return by_menu


def with_function_hide_rules_v1(
    setting: dict[str, Any] | None,
    extra_rules: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Copia da configuracao do processo com as regras da funcao acrescentadas (sem gravar nada)."""
    if setting is None or not extra_rules:
        return setting
    merged = dict(setting)
    merged["process_subsequent_fields"] = list(setting.get("process_subsequent_fields") or []) + extra_rules
    return merged
