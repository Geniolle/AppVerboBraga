"""Livraria na app: campanhas, check-in, pontos e vouchers de quem entrou.

Regras: docs/specs/livraria-pontos-v1.md e docs/specs/livraria-campanhas-v1.md.

Quem compra nao tem menus da Livraria: vale o modulo ativo na entidade, e cada pessoa so ve o que e seu.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from appgenesis.domains.modules.permissions import require_module_access
from appgenesis.modules.bookstore.campaigns import current_campaigns, describe
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.points import claim_checkin, member_of_user, wallet
from appgenesis.modules.bookstore.settings import PointsRules, points_rules
from appgenesis.modules.menus import BOOKSTORE_MODULE_KEY
from appgenesis.services.mobile_sessions import MobileActor


def _euros(value: Any) -> str:
    return f"{value:.2f} €".replace(".", ",")


def _has_module(session: Session, entity_id: int) -> bool:
    try:
        require_module_access(session, entity_id, BOOKSTORE_MODULE_KEY)
    except HTTPException:
        return False
    return True


def campaigns_view(session: Session, entity_id: int) -> list[dict[str, Any]]:
    """As campanhas em vigor, ja em texto. Nao dependem dos pontos: um desconto vale para toda a gente."""
    if not _has_module(session, entity_id):
        return []
    return [
        {
            "id": row.id, "title": row.name, "offer": describe(session, row), "message": row.message or "",
            "until": "Só hoje" if row.starts_on == row.ends_on else f"Até {row.ends_on:%d/%m/%Y}",
        }
        for row in current_campaigns(session, entity_id)
    ]


def _earning(rules: PointsRules) -> str:
    parts = [
        f"{count} {'ponto' if count == 1 else 'pontos'} por cada {unit}"
        for count, unit in ((rules.per_euro, "euro"), (rules.per_book, "livro")) if count
    ]
    return f"Com check-in, ganha {' e '.join(parts)}."


def points_view(session: Session, entity_id: int, entity_user_id: int | None) -> dict[str, Any] | None:
    """O saldo e os vouchers, ja em texto. None: sem modulo, com os pontos desligados ou sem pessoa."""
    if not _has_module(session, entity_id):
        return None
    rules = points_rules(session, entity_id)
    member_id = member_of_user(session, entity_id, entity_user_id) if rules.enabled else None
    if member_id is None:
        return None
    mine = wallet(session, entity_id, member_id)
    missing = rules.voucher_points - mine.points
    return {
        "earning": _earning(rules),
        "balance": f"{mine.points} {'ponto' if mine.points == 1 else 'pontos'}",
        "missing": f"{'Falta' if missing == 1 else 'Faltam'} {missing} para um voucher de {_euros(rules.voucher_value)}"
                   if missing > 0 else "",
        "vouchers": [
            (f"Voucher de {_euros(row.amount)}",
             f"Em compras a partir de {_euros(row.minimum)}, até {row.expires_at:%d/%m/%Y}")
            for row in mine.vouchers
        ],
    }


def check_in(session: Session, actor: MobileActor, token: str) -> dict[str, Any]:
    try:
        require_module_access(session, actor.entity_id, BOOKSTORE_MODULE_KEY)
    except HTTPException as error:
        raise CatalogError(error.detail) from error
    claim_checkin(session, actor.entity_id, actor.entity_user_id, token)
    session.commit()
    return {"message": "Check-in feito. Esta compra dá pontos."}


__all__ = ["campaigns_view", "check_in", "points_view"]
