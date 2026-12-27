"""Valores partilhados pelos ecras da Livraria."""

from __future__ import annotations

from typing import Any


def money(value: Any) -> str:
    return f"{value:,.2f}".replace(",", " ").replace(".", ",") + " €"


def record_key(value: str) -> int | None:
    """Numero ou id vindo do endereco. Qualquer outra coisa devolve None."""
    return int(value) if value.isascii() and value.isdigit() and len(value) <= 9 else None


__all__ = ["money", "record_key"]
