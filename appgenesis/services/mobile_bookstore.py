"""Livraria na app: check-in, pontos e vouchers de quem entrou. docs/specs/livraria-pontos-v1.md

Quem compra nao tem menus da Livraria: vale o modulo ativo na entidade, e cada pessoa so ve o que e seu.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from appgenesis.domains.modules.permissions import require_module_access
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.points import claim_checkin, member_of_user, wallet
from appgenesis.modules.bookstore.settings import points_rules
from appgenesis.modules.menus import BOOKSTORE_MODULE_KEY
from appgenesis.services.mobile_sessions import MobileActor


def _euros(value: Any) -> str:
    return f"{value:.2f} €".replace(".", ",")


def points_view(session: Session, entity_id: int, entity_user_id: int | None) -> dict[str, Any] | None:
    """O saldo e os vouchers, ja em texto. None: sem modulo, com os pontos desligados ou sem pessoa."""
    try:
        require_module_access(session, entity_id, BOOKSTORE_MODULE_KEY)
    except HTTPException:
        return None
    rules = points_rules(session, entity_id)
    member_id = member_of_user(session, entity_id, entity_user_id) if rules.enabled else None
    if member_id is None:
        return None
    mine = wallet(session, entity_id, member_id)
    missing = rules.voucher_points - mine.points
    return {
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


__all__ = ["check_in", "points_view"]
