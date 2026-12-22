"""Campos com Ocupacao = Multiplicar nos formularios dos subprocessos administrativos.

A regra vem da Configuracao dos campos do processo (`process_quantity_fields`); aqui so se liga o
formulario Jinja (varias linhas com + e -) a essa regra. As linhas ficam num JSON em texto, com a
chave quantity__<menu>__<regra>, igual aos restantes processos.
Spec: docs/specs/campo-multiplicar-v1.md (seccao "Subprocessos administrativos").
"""

from __future__ import annotations

import json
from typing import Any

from appgenesis.services.profile import parse_menu_process_quantity_values
from appgenesis.services.process_settings.multiply_link import (
    find_duplicate_unique_row_v1,
    multiply_unique_duplicate_message_v1,
)

QUANTITY_KEY_PREFIX = "quantity__"
INPUT_PREFIX = "process_multi__"


# ###################################################################################
# (1) REGRAS DO FORMULARIO
# ###################################################################################
def group_multiply_fields_v1(
    fields: list[dict[str, Any]],
    raw_rules: Any,
    menu_key: str,
    values: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Troca os campos de cada regra Multiplicar por um bloco unico, na posicao do 1.o campo da regra.

    Regra com campos fora desta aba e ignorada: os campos continuam simples.
    """
    from appgenesis.routes.profile.handlers.profile_common import _normalize_process_quantity_rules

    field_by_key = {str(field.get("key") or ""): field for field in fields}
    block_by_field: dict[str, dict[str, Any]] = {}
    for rule in _normalize_process_quantity_rules(raw_rules):
        keys = rule["repeated_field_keys"]
        if any(key not in field_by_key or key in block_by_field for key in keys):
            continue
        storage_key = f"{QUANTITY_KEY_PREFIX}{menu_key}__{rule['key']}"
        rule_fields = [
            {**field_by_key[key], "input_name": f"{INPUT_PREFIX}{rule['key']}__{key}"} for key in keys
        ]
        block = {
            "key": storage_key,
            "label": rule_fields[0].get("label") or rule["label"],
            "field_type": "multiply",
            "rule": rule,
            "fields": rule_fields,
            "rows": parse_menu_process_quantity_values((values or {}).get(storage_key)) or [{}],
        }
        block_by_field.update({key: block for key in keys})

    result: list[dict[str, Any]] = []
    for field in fields:
        block = block_by_field.get(str(field.get("key") or ""))
        if block is None:
            result.append(field)
        elif field is field_by_key[block["rule"]["repeated_field_keys"][0]]:
            result.append(block)
    return result


# ###################################################################################
# (2) LEITURA DO PEDIDO
# ###################################################################################
def read_multiply_rows_v1(form: Any, fields: list[dict[str, Any]]) -> tuple[dict[str, str], str]:
    """Devolve ({chave: JSON das linhas}, erro). Bloco que nao veio no pedido nao entra no resultado."""
    values: dict[str, str] = {}
    for block in fields:
        if block.get("field_type") != "multiply":
            continue
        rule = block["rule"]
        columns = {field["key"]: form.getlist(field["input_name"]) for field in block["fields"]}
        if not any(columns.values()):
            continue
        rows: list[dict[str, str]] = []
        for index in range(max(len(column) for column in columns.values())):
            row: dict[str, str] = {}
            for field in block["fields"]:
                column = columns[field["key"]]
                value = str(column[index] or "").strip() if index < len(column) else ""
                size = field.get("size")
                if isinstance(size, int) and size > 0:
                    value = value[:size]
                if value:
                    row[field["key"]] = value
            if row:
                rows.append(row)
        if len(rows) > rule["max_items"]:
            return {}, f"'{block['label']}': o máximo é {rule['max_items']} linhas."
        unique_fields = rule["repeated_field_keys"][:1] if rule["mode"] == "multiply_unique" else rule["unique_fields"]
        duplicate_row = find_duplicate_unique_row_v1(rows, unique_fields)
        if duplicate_row:
            labels = [str(f.get("label") or f["key"]) for f in block["fields"] if f["key"] in unique_fields]
            return {}, multiply_unique_duplicate_message_v1(str(block["label"]), labels, duplicate_row)
        values[block["key"]] = json.dumps(rows, ensure_ascii=False) if rows else ""
    return values, ""
