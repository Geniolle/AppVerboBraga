"""Livraria na app: campanhas, check-in, pontos e vouchers de quem entrou.

Regras: docs/specs/livraria-pontos-v1.md e docs/specs/livraria-campanhas-v1.md.

Quem compra nao tem menus da Livraria: vale a loja que serve a entidade da pessoa, que pode ser de outra entidade
(docs/specs/livraria-entidades-v1.md). Cada pessoa so ve o que e seu.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from appgenesis.modules.bookstore.buyers import store_of
from appgenesis.modules.bookstore.campaigns import current_campaigns, describe
from appgenesis.modules.bookstore.points import BOOKSTORE, buyer_of_user, checkin_identity, claim_checkin, find_checkin, wallet
from appgenesis.modules.bookstore.settings import PointsRules, points_rules
from appgenesis.services.mobile_sessions import MobileActor


def _euros(value: Any) -> str:
    return f"{value:.2f} €".replace(".", ",")


def campaigns_view(session: Session, entity_id: int) -> list[dict[str, Any]]:
    """As campanhas em vigor, ja em texto. Nao dependem dos pontos: um desconto vale para toda a gente."""
    store_id = store_of(session, entity_id)
    if store_id is None:
        return []
    return [
        {
            "id": row.id, "title": row.name, "offer": describe(session, row), "message": row.message or "",
            "until": "Só hoje" if row.starts_on == row.ends_on else f"Até {row.ends_on:%d/%m/%Y}",
        }
        for row in current_campaigns(session, store_id)
    ]


def _earning(rules: PointsRules) -> str:
    parts = [
        f"{count} {'ponto' if count == 1 else 'pontos'} por cada {unit}"
        for count, unit in ((rules.per_euro, "euro"), (rules.per_book, "livro")) if count
    ]
    return f"Com check-in, ganha {' e '.join(parts)}."


def points_view(session: Session, entity_id: int, entity_user_id: int | None) -> dict[str, Any] | None:
    """O saldo e os vouchers, ja em texto. None: sem loja, com os pontos desligados ou sem pessoa."""
    store_id = store_of(session, entity_id)
    if store_id is None:
        return None
    rules = points_rules(session, store_id)
    buyer = buyer_of_user(session, entity_id, entity_user_id) if rules.enabled else None
    if buyer is None:
        return None
    mine = wallet(session, store_id, buyer)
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
    claim_checkin(session, actor.entity_id, actor.entity_user_id, token)
    row = find_checkin(session, token)
    message = ("Check-in feito. Esta compra dá pontos." if row.shop == BOOKSTORE
               else f"Check-in feito em {checkin_identity(session, row)[0]}.")
    session.commit()
    return {"message": message}


__all__ = ["campaigns_view", "check_in", "points_view"]
