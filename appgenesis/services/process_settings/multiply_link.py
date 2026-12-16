"""Multiplicar ligado a um campo de quantidade: o numero indicado manda no numero de linhas.

Spec: docs/specs/multiplicar-campo-quantidade-v1.md
"""

from __future__ import annotations

from typing import Any


def _count(raw_value: Any, max_items: int) -> int:
    clean = str(raw_value or "").strip()
    return min(int(clean), max_items) if clean.isascii() and clean.isdigit() else 0


def apply_multiply_quantity_link_v1(
    submitted: list[dict[str, str]],
    stored: list[dict[str, str]],
    new_value: Any,
    old_value: Any,
    max_items: int,
) -> tuple[list[dict[str, str]], bool]:
    """Devolve (linhas a gravar, recusar).

    Recusa baixar o numero quando ha linhas gravadas com dados acima dele. Com o numero igual ao
    gravado, essas linhas (dados anteriores a ligacao) ficam intactas: nunca se apaga sem querer.
    """
    count = _count(new_value, max_items)
    extra = [item for item in stored[count:] if any(str(value or "").strip() for value in item.values())]
    if extra and str(new_value or "").strip() != str(old_value or "").strip():
        return list(stored), True
    return list(submitted[:count]) + extra, False


def multiply_quantity_blocked_message_v1(quantity_label: str, rule_label: str, stored_count: int) -> str:
    return (
        f"'{quantity_label}' é menor que o número de linhas gravadas em '{rule_label}' ({stored_count}). "
        f"Indique {stored_count}, limpe as linhas a mais, grave e só depois diminua."
    )


# ###################################################################################
# (2) CHAVE UNICA DO GRUPO MULTIPLICAR
# ###################################################################################
def find_duplicate_unique_row_v1(items: list[dict[str, Any]], unique_fields: list[str]) -> int:
    """Chave unica (Configuracao dos campos): a combinacao dos campos marcados nao se repete entre linhas.

    Devolve o numero (1..n) da primeira linha repetida, ou 0. Linhas com a chave toda vazia nao contam.
    """
    keys = [str(key or "").strip().lower() for key in unique_fields or [] if str(key or "").strip()]
    if not keys:
        return 0
    seen: set[tuple[str, ...]] = set()
    for index, item in enumerate(items or [], start=1):
        if not isinstance(item, dict):
            continue
        combo = tuple(str(item.get(key) or "").strip().casefold() for key in keys)
        if not any(combo):
            continue
        if combo in seen:
            return index
        seen.add(combo)
    return 0


def multiply_unique_duplicate_message_v1(rule_label: str, field_labels: list[str], row_number: int) -> str:
    joined = " + ".join(label for label in field_labels if label)
    return f"'{rule_label}': a linha {row_number} repete {joined} de outra linha. Cada combinação só pode existir uma vez."
