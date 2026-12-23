from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from appgenesis.services.process_settings.normalizers import (
    menu_row_entity_id_v1,
    SIDEBAR_MENU_ADDITIONAL_FIELDS_PROTECTED_KEYS,
    _load_menu_config,
    _menu_exists,
    _normalize_custom_field_key,
    _normalize_menu_key,
    _normalize_sentence_case_text,
    _resolve_legacy_menu_alias,
    ensure_sidebar_menu_settings_defaults,
)
from appgenesis.services.department_memberships import (
    READ_ONLY_SOURCE_CONTACTOS_DEPARTAMENTOS,
    normalize_scale_rule_options,
)
from appgenesis.services.process_settings.additional_field_service import (
    normalize_menu_process_additional_fields,
)


def _build_process_quantity_rule_key_v1(rule_label: str, fallback_index: int) -> str:
    clean_key = _normalize_menu_key(rule_label)
    if clean_key:
        return f"qty_{clean_key}"
    return f"qty_regra_{fallback_index + 1}"


def _normalize_process_quantity_max_items_v1(raw_value: Any) -> int:
    try:
        parsed_value = int(str(raw_value or "").strip())
    except (TypeError, ValueError):
        return 1
    return max(1, min(parsed_value, 50))


def normalize_menu_process_quantity_fields(raw_fields: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_fields, (list, tuple, set)):
        return []

    normalized_fields: list[dict[str, Any]] = []
    seen_rule_keys: set[str] = set()

    for row_index, raw_item in enumerate(raw_fields):
        if not isinstance(raw_item, dict):
            continue

        rule_label = _normalize_sentence_case_text(
            raw_item.get("label") or raw_item.get("rule_label") or raw_item.get("name")
        )
        raw_repeated_field_keys = (
            raw_item.get("repeated_field_keys")
            or raw_item.get("repeatedFieldKeys")
            or raw_item.get("field_keys")
            or []
        )
        if isinstance(raw_repeated_field_keys, str):
            try:
                parsed_repeated_field_keys = json.loads(raw_repeated_field_keys)
            except (TypeError, ValueError, json.JSONDecodeError):
                parsed_repeated_field_keys = [
                    chunk
                    for chunk in re.split(r"[,;\n\r]+", raw_repeated_field_keys)
                    if str(chunk or "").strip()
                ]
        else:
            parsed_repeated_field_keys = raw_repeated_field_keys

        repeated_field_keys: list[str] = []
        seen_repeated_field_keys: set[str] = set()
        if isinstance(parsed_repeated_field_keys, (list, tuple, set)):
            for raw_field_key in parsed_repeated_field_keys:
                clean_field_key = _normalize_custom_field_key(raw_field_key)
                if not clean_field_key or clean_field_key in seen_repeated_field_keys:
                    continue
                seen_repeated_field_keys.add(clean_field_key)
                repeated_field_keys.append(clean_field_key)

        header_key = _normalize_custom_field_key(
            raw_item.get("header_key") or raw_item.get("headerKey")
        )
        max_items = _normalize_process_quantity_max_items_v1(
            raw_item.get("max_items") or raw_item.get("maxItems")
        )
        item_label = (
            _normalize_sentence_case_text(
                raw_item.get("item_label") or raw_item.get("itemLabel") or "Item"
            )
            or "Item"
        )

        rule_key = _normalize_menu_key(
            raw_item.get("key") or raw_item.get("rule_key") or raw_item.get("ruleKey")
        )
        if not rule_key:
            rule_key = _build_process_quantity_rule_key_v1(
                rule_label or item_label, row_index
            )

        # Multiplicar: sem campo origem; a quantidade e o numero de blocos (+ e -). Modos fora de Multiplicar sao ignorados.
        mode = str(raw_item.get("mode") or "").strip().lower()

        if (
            mode not in {"multiply", "multiply_unique"}
            or not rule_label
            or not repeated_field_keys
            or rule_key in seen_rule_keys
        ):
            continue

        seen_rule_keys.add(rule_key)
        # So leitura: valores vindos de Contactos (entity_department_memberships). Nunca gravados em Meus dados.
        read_only_source = str(raw_item.get("read_only_source") or "").strip().lower()
        if read_only_source != READ_ONLY_SOURCE_CONTACTOS_DEPARTAMENTOS:
            read_only_source = ""
        normalized_fields.append(
            {
                "key": rule_key,
                "label": rule_label,
                "mode": mode,
                "repeated_field_keys": repeated_field_keys,
                "header_key": header_key,
                "quantity_field_key": _normalize_custom_field_key(raw_item.get("quantity_field_key")),
                "max_items": max_items,
                "item_label": item_label,
                "read_only_source": read_only_source,
                "read_only_fields": _normalize_read_only_fields(raw_item.get("read_only_fields"), repeated_field_keys),
                "unique_fields": _normalize_read_only_fields(raw_item.get("unique_fields"), repeated_field_keys),
                **normalize_scale_rule_options(raw_item, repeated_field_keys),
            }
        )

    return normalized_fields


def _normalize_read_only_fields(raw_value: Any, repeated_field_keys: list[str]) -> list[str]:
    """Campos do grupo marcados como so leitura (subconjunto de repeated_field_keys, sem repetidos)."""
    allowed = set(repeated_field_keys)
    result: list[str] = []
    for raw_key in raw_value or []:
        key = str(raw_key or "").strip().lower()
        if key in allowed and key not in result:
            result.append(key)
    return result


def update_sidebar_menu_process_quantity_fields_v1(
    session: Session,
    menu_key: str,
    raw_fields: Any,
) -> tuple[bool, str]:
    clean_menu_key = _resolve_legacy_menu_alias(menu_key)

    if not clean_menu_key:
        return False, "Menu inválido."

    if clean_menu_key in SIDEBAR_MENU_ADDITIONAL_FIELDS_PROTECTED_KEYS:
        return False, "Este processo não permite Campos Quantidade."

    ensure_sidebar_menu_settings_defaults(session)

    if not _menu_exists(session, clean_menu_key):
        return False, "Menu não encontrado."

    menu_config = _load_menu_config(session, clean_menu_key)
    additional_fields = normalize_menu_process_additional_fields(
        menu_config.get("additional_fields")
    )
    additional_fields_by_key = {
        str(field.get("key") or "").strip().lower(): field
        for field in additional_fields
        if str(field.get("key") or "").strip()
    }
    header_keys = {
        field_key
        for field_key, field in additional_fields_by_key.items()
        if str(field.get("field_type") or "").strip().lower() == "header"
    }

    normalized_fields = normalize_menu_process_quantity_fields(raw_fields)
    validated_fields: list[dict[str, Any]] = []
    seen_rule_keys: set[str] = set()

    for row_index, item in enumerate(normalized_fields):
        rule_key = str(item.get("key") or "").strip().lower()
        rule_label = str(item.get("label") or "").strip()
        repeated_field_keys = [
            str(raw_field_key or "").strip().lower()
            for raw_field_key in (item.get("repeated_field_keys") or [])
            if str(raw_field_key or "").strip()
        ]
        header_key = str(item.get("header_key") or "").strip().lower()
        item_label = str(item.get("item_label") or "").strip() or "Item"
        max_items = _normalize_process_quantity_max_items_v1(item.get("max_items"))
        rule_mode = str(item.get("mode") or "").strip().lower()

        if not rule_label:
            return False, f"Informe o nome da regra na linha {row_index + 1}."

        if not rule_key:
            return False, f"Regra inválida na linha {row_index + 1}."

        if rule_key in seen_rule_keys:
            return False, f"Já existe uma regra com a chave '{rule_key}'."
        seen_rule_keys.add(rule_key)

        if rule_mode not in {"multiply", "multiply_unique"}:
            return False, f"Modo inválido na regra '{rule_label}'."

        if not repeated_field_keys:
            return False, f"Selecione os campos repetidos da regra '{rule_label}'."

        validated_repeated_field_keys: list[str] = []
        seen_repeated_field_keys: set[str] = set()
        for repeated_field_key in repeated_field_keys:
            repeated_field_meta = additional_fields_by_key.get(repeated_field_key)
            if repeated_field_meta is None:
                return (
                    False,
                    f"Os campos repetidos da regra '{rule_label}' devem existir em Campos adicionais.",
                )
            repeated_field_type = (
                str(repeated_field_meta.get("field_type") or "").strip().lower()
            )
            if repeated_field_type == "header":
                return False, f"A regra '{rule_label}' não pode repetir cabeçalhos."
            if repeated_field_key in seen_repeated_field_keys:
                continue
            seen_repeated_field_keys.add(repeated_field_key)
            validated_repeated_field_keys.append(repeated_field_key)

        if header_key and header_key not in header_keys:
            return (
                False,
                f"O cabeçalho da regra '{rule_label}' deve existir em Campos adicionais.",
            )

        validated_fields.append(
            {
                "key": rule_key,
                "label": rule_label,
                "mode": rule_mode,
                "repeated_field_keys": validated_repeated_field_keys,
                "header_key": header_key,
                "max_items": max_items,
                "item_label": item_label,
            }
        )

    # Regras Multiplicar sao geridas pela ocupacao do campo; preserva as que nao vieram do formulario.
    for stored_rule in menu_config.get("process_quantity_fields") or []:
        stored_key = str(stored_rule.get("key") or "").strip().lower()
        if str(stored_rule.get("mode") or "") in {"multiply", "multiply_unique"} and stored_key not in seen_rule_keys:
            validated_fields.append(stored_rule)

    menu_config["process_quantity_fields"] = validated_fields

    session.execute(
        text(
            """
            UPDATE sidebar_menu_settings
            SET menu_config = :menu_config
            WHERE lower(trim(menu_key)) = :menu_key AND entity_id = :menu_entity_id
            """
        ),
        {
            "menu_key": clean_menu_key,
            "menu_entity_id": menu_row_entity_id_v1(session, clean_menu_key),
            "menu_config": json.dumps(menu_config, ensure_ascii=False),
        },
    )
    session.commit()

    return True, ""
