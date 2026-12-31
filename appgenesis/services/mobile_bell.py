"""Sino do app móvel: o mesmo que o sino do site (docs/specs/pendencias-home-sino-v1.md).

Conta as pendências do Início ("Para resolver" e "Aguardando confirmação") e as novidades do suporte.
Usado pelo `/home` do app e pelos avisos push: uma só lista de pendências.
"""

from __future__ import annotations

from typing import Any, Iterator

SHOWN_LIMIT = 5
TAG_CONFIRMAR = "Por confirmar"


def is_pendencia_card(card: dict[str, Any]) -> bool:
    is_pendencia = str(card.get("key", "")).startswith("pendencias-")
    is_confirmar = (card.get("tag") or {}).get("label") == TAG_CONFIRMAR
    return is_pendencia or is_confirmar


def pendencia_rows(cards: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Linhas abríveis das pendências dos cartões. Sem registo para abrir, não entra."""
    for card in cards:
        if not is_pendencia_card(card):
            continue
        for group in card.get("groups", []):
            for row in group.get("rows", []):
                target = row.get("open")
                if not target or not target.get("record"):
                    continue
                yield {
                    "menu": target["menu"],
                    "record": target["record"],
                    "title": card.get("title") or "AppGenesis",
                    "text": row.get("text") or "",
                }


def build_bell(cards: list[dict[str, Any]], support_unread_total: int) -> dict[str, Any]:
    """Número do sino e até cinco pendências para o popup. `pending_total` conta todas."""
    rows = list(pendencia_rows(cards))
    return {
        "pending_total": len(rows),
        "support_unread_total": int(support_unread_total or 0),
        "items": rows[:SHOWN_LIMIT],
    }


__all__ = ["SHOWN_LIMIT", "build_bell", "is_pendencia_card", "pendencia_rows"]
