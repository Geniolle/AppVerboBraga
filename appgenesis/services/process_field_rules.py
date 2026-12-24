"""Regras dos campos de um processo ao gravar: tipo, obrigatorio, linhas, datas e estado.

So transforma valores: sem base de dados nem HTTP. Usado pelo site e pelo servico de gravacao.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any


# ###################################################################################
# (1) CONFIGURACAO DO CAMPO
# ###################################################################################
PROCESS_FIELD_TYPES = {"text", "nome", "number", "email", "phone", "date", "flag", "list", "rows", "longtext"}
PROCESS_TEXTUAL_FIELD_TYPES = {"text", "nome", "number", "email", "phone"}
PROCESS_DEFAULT_FIELD_TYPE = "text"


def _normalize_process_field_type(raw_field_type: Any) -> str:
    clean_field_type = str(raw_field_type or PROCESS_DEFAULT_FIELD_TYPE).strip().lower()
    if clean_field_type in PROCESS_FIELD_TYPES:
        return clean_field_type
    return PROCESS_DEFAULT_FIELD_TYPE


def _normalize_process_field_size(raw_size: Any, field_type: str) -> int | None:
    if field_type not in PROCESS_TEXTUAL_FIELD_TYPES:
        return None
    try:
        parsed_size = int(str(raw_size or "").strip())
    except (TypeError, ValueError):
        return 255
    return max(1, min(parsed_size, 255))


def _normalize_process_field_required(raw_required: Any) -> bool:
    if isinstance(raw_required, bool):
        return raw_required
    clean_value = str(raw_required or "").strip().lower()
    return clean_value in {"1", "true", "sim", "yes", "on"}


def _normalize_process_quantity_rules(raw_rules: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_rules, list):
        return []

    normalized_rules: list[dict[str, Any]] = []
    for raw_rule in raw_rules:
        if not isinstance(raw_rule, dict):
            continue
        rule_key = str(raw_rule.get("key") or "").strip().lower()
        header_key = str(raw_rule.get("header_key") or "").strip().lower()
        item_label = str(raw_rule.get("item_label") or "").strip() or "Item"
        try:
            max_items = int(str(raw_rule.get("max_items") or "").strip())
        except (TypeError, ValueError):
            max_items = 1
        repeated_field_keys: list[str] = []
        seen_repeated_keys: set[str] = set()
        for raw_field_key in raw_rule.get("repeated_field_keys") or []:
            clean_field_key = str(raw_field_key or "").strip().lower()
            if not clean_field_key or clean_field_key in seen_repeated_keys:
                continue
            seen_repeated_keys.add(clean_field_key)
            repeated_field_keys.append(clean_field_key)
        # Multiplicar: sem campo origem; o numero de blocos vem de + e -. Regras sem modo valido sao ignoradas.
        rule_mode = str(raw_rule.get("mode") or "").strip().lower()
        if rule_mode not in {"multiply", "multiply_unique"} or not rule_key or not repeated_field_keys:
            continue
        normalized_rules.append(
            {
                "key": rule_key,
                "label": str(raw_rule.get("label") or rule_key).strip() or rule_key,
                "mode": rule_mode,
                "repeated_field_keys": repeated_field_keys,
                "header_key": header_key,
                "quantity_field_key": str(raw_rule.get("quantity_field_key") or "").strip().lower(),
                "max_items": max(1, min(max_items, 50)),
                "item_label": item_label,
                "read_only_source": str(raw_rule.get("read_only_source") or "").strip().lower(),
                "read_only_fields": [
                    str(key or "").strip().lower()
                    for key in (raw_rule.get("read_only_fields") or [])
                    if str(key or "").strip().lower() in repeated_field_keys
                ],
                "unique_fields": [
                    str(key or "").strip().lower()
                    for key in (raw_rule.get("unique_fields") or [])
                    if str(key or "").strip().lower() in repeated_field_keys
                ],
            }
        )
    return normalized_rules


# ###################################################################################
# (2) CAMPOS DA ABA
# ###################################################################################
def _build_process_sections(process_visible_field_rows: Any) -> list[dict[str, Any]]:
    if not isinstance(process_visible_field_rows, list):
        return []

    section_map: dict[str, dict[str, Any]] = {}
    section_order: list[str] = []
    for raw_row in process_visible_field_rows:
        if not isinstance(raw_row, dict):
            continue
        field_key = str(raw_row.get("field_key") or "").strip().lower()
        if not field_key:
            continue
        header_key = str(raw_row.get("header_key") or "").strip().lower()
        section_key = header_key or "__geral__"
        if section_key not in section_map:
            section_map[section_key] = {"key": section_key, "fields": []}
            section_order.append(section_key)
        section_map[section_key]["fields"].append(field_key)

    sections = [section_map[section_key] for section_key in section_order if section_key in section_map]
    if len(sections) == 1 and str(sections[0].get("key") or "") == "__geral__":
        return [
            {"key": f"field:{field_key}", "fields": [field_key]}
            for field_key in sections[0].get("fields", [])
            if str(field_key or "").strip()
        ]
    return sections


def _resolve_process_section_fields(
    process_visible_field_rows: Any,
    requested_section_key: str,
) -> list[str]:
    sections = _build_process_sections(process_visible_field_rows)
    if not sections:
        return []

    clean_section_key = str(requested_section_key or "").strip()
    selected_section = next(
        (
            section
            for section in sections
            if str(section.get("key") or "") == clean_section_key
        ),
        None,
    )
    if selected_section is None:
        selected_section = sections[0]
    return [
        str(field_key or "").strip().lower()
        for field_key in selected_section.get("fields", [])
        if str(field_key or "").strip()
    ]


# ###################################################################################
# (3) VALORES ENVIADOS
# ###################################################################################
def _submitted_process_field_value_v1(submitted_form: Any, input_name: str, field_type: str) -> str:
    # Lista em checkbox envia varios valores com o mesmo nome: junta como "a, b".
    if field_type == "list" and hasattr(submitted_form, "getlist"):
        values = [str(raw or "").strip() for raw in submitted_form.getlist(input_name)]
        return ", ".join(value for value in values if value)
    return str(submitted_form.get(input_name) or "").strip()


def _conditional_field_rule_met_v1(rule: Any, submitted_form: Any) -> bool:
    # Avalia editable_when / required_when: valor do campo de gatilho igual ao valor da regra.
    if not isinstance(rule, dict):
        return False
    trigger_field = str(rule.get("trigger_field") or "").strip().lower()
    trigger_value = str(rule.get("trigger_value") or "").strip().lower()
    operator = str(rule.get("operator") or "equals").strip().lower()
    submitted_trigger = str(submitted_form.get(f"process_field__{trigger_field}") or "").strip().lower()
    if not trigger_field:
        return False
    if operator == "is_not_empty":
        return bool(submitted_trigger)
    return submitted_trigger == trigger_value


def _normalize_rows_submission_v1(raw_value: Any, row_fields: list[dict[str, Any]]) -> tuple[list[dict[str, str]], list[int]]:
    # Campo "rows" (ex.: Musica + Tom): devolve as linhas preenchidas e os numeros das linhas incompletas.
    try:
        raw_rows = json.loads(str(raw_value or "[]"))
    except (TypeError, ValueError):
        return [], []
    if not isinstance(raw_rows, list):
        return [], []
    keys = [str(field.get("key") or "") for field in row_fields]
    required_keys = [str(field.get("key") or "") for field in row_fields if field.get("required")]
    clean_rows: list[dict[str, str]] = []
    incomplete_rows: list[int] = []
    for raw_row in raw_rows[:50]:
        if not isinstance(raw_row, dict):
            continue
        clean_row = {key: str(raw_row.get(key) or "").strip()[:200] for key in keys if key}
        if not any(clean_row.values()):
            continue
        row_number = len(clean_rows) + 1
        if any(not clean_row.get(key) for key in required_keys):
            incomplete_rows.append(row_number)
        clean_rows.append(clean_row)
    return [row for index, row in enumerate(clean_rows, start=1) if index not in incomplete_rows], incomplete_rows


def _is_negative_number_v1(raw_value: str) -> bool:
    try:
        return Decimal(str(raw_value).replace(",", ".")) < 0
    except InvalidOperation:
        return False


def _parse_process_date_value(raw_value: Any) -> date | None:
    clean_value = str(raw_value or "").strip()
    if not clean_value:
        return None
    for date_format in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(clean_value, date_format).date()
        except ValueError:
            continue
    return None


# ###################################################################################
# (4) VALORES CALCULADOS E ESTADO
# ###################################################################################
WEEKDAY_NAMES_PT_V1 = (
    "Segunda-feira",
    "Terça-feira",
    "Quarta-feira",
    "Quinta-feira",
    "Sexta-feira",
    "Sábado",
    "Domingo",
)


def _apply_auto_document_number_v1(values: dict[str, str], field_key: str, meta: dict[str, Any]) -> None:
    """Numero calculado a partir de uma data (ex.: Entradas: R + AAMMDD da Data), como uma formula."""
    rule = meta.get("auto_document_number")
    if not isinstance(rule, dict):
        return
    date_key = str(rule.get("date_field") or "").strip().lower()
    prefix = str(rule.get("prefix") or "")
    try:
        parsed_date = datetime.strptime(str(values.get(date_key) or ""), "%Y-%m-%d")
    except ValueError:
        values.pop(field_key, None)
        return
    if str(rule.get("format") or "") == "weekday":
        values[field_key] = WEEKDAY_NAMES_PT_V1[parsed_date.weekday()]
        return
    values[field_key] = f"{prefix}{parsed_date.strftime('%y%m%d')}"


def _record_state_from_status_value_v1(raw_value: Any) -> str | None:
    """Campo Estado do registo (ex.: Ativo/Inativo) -> estado do registo; None se vazio/desconhecido."""
    clean_value = str(raw_value or "").strip().lower()
    if clean_value in {"inativo", "inactive"}:
        return "inativo"
    if clean_value in {"ativo", "active"}:
        return "ativo"
    return None


def _record_status_label_v1(state: str) -> str:
    return "Inativo" if state == "inativo" else "Ativo"
