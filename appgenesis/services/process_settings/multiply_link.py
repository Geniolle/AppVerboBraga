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
