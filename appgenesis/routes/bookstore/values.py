"""Valores partilhados pelos ecras da Livraria."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

CENT = Decimal("0.01")


def cents(value: Any) -> Decimal:
    """Meio centimo para cima, como nas vendas e nos relatorios."""
    return Decimal(str(value)).quantize(CENT, ROUND_HALF_UP)


def money(value: Any) -> str:
    # O "+ 0" tira o sinal de um zero negativo: -3 livros a 0,00 dava "-0,00".
    return f"{cents(value) + 0:,.2f}".replace(",", " ").replace(".", ",") + " €"


def record_key(value: str) -> int | None:
    """Numero ou id vindo do endereco. Qualquer outra coisa devolve None."""
    return int(value) if value.isascii() and value.isdigit() and len(value) <= 9 else None


__all__ = ["cents", "money", "record_key"]
