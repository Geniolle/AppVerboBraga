"""Check-in por QR, pontos e vouchers da Livraria. docs/specs/livraria-pontos-v1.md

O saldo e a soma do extrato. Um voucher e um desconto da venda, nunca um pagamento.
Quem grava uma venda, uma divida ou uma anulacao ja bloqueou a entidade. Nenhuma funcao faz commit.

A Cantina usa o mesmo check-in, so para saber quem compra: sem pontos nem vouchers. O QR abre o mesmo endereco nas
duas lojas, porque a app instalada so le esse; a loja e a que ficou gravada no codigo (BookstoreCheckin.shop).
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import ROUND_FLOOR, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select, tuple_, update
from sqlalchemy.orm import Session

from appgenesis.models import (
    BookstoreBuyerEntity, BookstoreCheckin, BookstorePoint, BookstoreSale, BookstoreVoucher, CanteenBuyerEntity,
    CanteenSale, EntityMember, EntityUser,
)
from appgenesis.modules.bookstore.buyers import Buyer, buyer_entities, has_store
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.settings import points_rules, store_identity
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.modules.canteen import settings as canteen_settings
from appgenesis.services.support_account import is_support_account_email

# Para ler o QR; depois de confirmado, para acabar a venda, mesmo que ela fique em espera.
QR_LIFE = timedelta(minutes=5)
CHECKIN_LIFE = timedelta(hours=12)
ZERO = Decimal("0")
CLOSED = "Este código já não serve. Peça outro ao balcão."


@dataclass
class Wallet:
    """O que uma pessoa tem: o saldo e os vouchers por usar, o que acaba primeiro a frente."""

    points: int = 0
    vouchers: list[BookstoreVoucher] = field(default_factory=list)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _last_day(days: int) -> datetime:
    """O fim do ultimo dia: o voucher vale ate a data que se mostra, inclusive."""
    day = _now().astimezone(ZoneInfo("Europe/Lisbon")) + timedelta(days=days)
    return day.replace(hour=23, minute=59, second=59, microsecond=0).astimezone(timezone.utc)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ###################################################################################
# (1) CHECK-IN
# ###################################################################################
@dataclass(frozen=True)
class CheckinShop:
    """O que muda no check-in entre a Livraria e a Cantina."""

    sale: type
    links: type
    enabled: Callable[[Session, int], bool]
    identity: Callable[[Session, int], tuple[str, str]]
    off: str


BOOKSTORE, CANTEEN = "livraria", "cantina"
SHOPS = {
    BOOKSTORE: CheckinShop(
        BookstoreSale, BookstoreBuyerEntity,
        lambda session, entity_id: has_store(session, entity_id) and points_rules(session, entity_id).enabled,
        store_identity, "O check-in está desligado. Liga-se no menu Caixa, em Campanhas."),
    CANTEEN: CheckinShop(
        CanteenSale, CanteenBuyerEntity, canteen_settings.checkin_enabled, canteen_settings.store_identity,
        "O check-in está desligado. Liga-se no menu Caixa, em Definições."),
}


def checkin_identity(session: Session, row: BookstoreCheckin) -> tuple[str, str]:
    """O nome e o logotipo da loja deste codigo."""
    return SHOPS[row.shop].identity(session, row.entity_id)


def checkin_buyers(session: Session, row: BookstoreCheckin) -> list[int]:
    """As entidades cujas pessoas podem confirmar este codigo."""
    return buyer_entities(session, row.entity_id, SHOPS[row.shop].links)


def create_checkin(
    session: Session, entity_id: int, actor: Actor, shop: str = BOOKSTORE
) -> tuple[BookstoreCheckin, str]:
    """O codigo so existe na resposta: na base de dados fica o hash."""
    rules = SHOPS[shop]
    if not rules.enabled(session, entity_id):
        raise CatalogError(rules.off)
    used = select(rules.sale.checkin_id).where(
        rules.sale.entity_id == entity_id, rules.sale.checkin_id.is_not(None))
    # Os que acabaram sem venda nao servem para nada.
    session.execute(delete(BookstoreCheckin).where(
        BookstoreCheckin.entity_id == entity_id, BookstoreCheckin.shop == shop, BookstoreCheckin.expires_at < _now(),
        BookstoreCheckin.id.not_in(used),
    ))
    token = secrets.token_urlsafe(24)
    row = BookstoreCheckin(
        entity_id=entity_id, shop=shop, token_hash=_hash(token), expires_at=_now() + QR_LIFE,
        created_by_user_id=actor.user_id, created_by_name=actor.name,
    )
    session.add(row)
    session.flush()
    return row, token


def find_checkin(session: Session, token: str) -> BookstoreCheckin | None:
    return session.scalar(select(BookstoreCheckin).where(BookstoreCheckin.token_hash == _hash(token)))


def find_open_checkin(session: Session, token: str) -> BookstoreCheckin | None:
    """O check-in deste codigo, por confirmar e dentro do prazo. Ler nao gasta o codigo."""
    return session.scalar(select(BookstoreCheckin).where(
        BookstoreCheckin.token_hash == _hash(token), BookstoreCheckin.member_id.is_(None),
        BookstoreCheckin.expires_at > _now(),
    ))


def buyer_of_user(session: Session, entity_id: int, entity_user_id: int | None) -> Buyer | None:
    """A pessoa desta conta na entidade. A conta de suporte nao e uma pessoa."""
    if entity_user_id is None:
        return None
    row = session.execute(
        select(EntityMember.id, EntityMember.email, EntityUser.login_email)
        .join(EntityUser, (EntityUser.entity_id == EntityMember.entity_id) & (EntityUser.member_id == EntityMember.id))
        .where(EntityUser.entity_id == entity_id, EntityUser.id == entity_user_id, EntityMember.deleted_at.is_(None))
    ).first()
    if row is None or is_support_account_email(row.email) or is_support_account_email(row.login_email):
        return None
    return Buyer(entity_id, row.id)


def claim_checkin(session: Session, entity_id: int, entity_user_id: int | None, token: str) -> Buyer:
    """Liga o codigo a pessoa, uma so vez. Repetir com a mesma pessoa nao e erro. Devolve a pessoa.

    entity_id e a entidade da conta. A loja e a do codigo.
    """
    row = find_checkin(session, token)
    closed = CatalogError(CLOSED)
    if row is None:
        raise closed
    name = checkin_identity(session, row)[0]
    if entity_id not in checkin_buyers(session, row):
        raise CatalogError(f"Este código é de {name}. A entidade desta conta não compra nesta loja.")
    buyer = buyer_of_user(session, entity_id, entity_user_id)
    if buyer is None:
        raise CatalogError("Esta conta não pode fazer check-in.")
    if (row.member_entity_id, row.member_id) == buyer:
        return buyer
    if not SHOPS[row.shop].enabled(session, row.entity_id):
        raise CatalogError(f"O check-in está desligado em {name}.")
    now = _now()
    claimed = session.execute(
        update(BookstoreCheckin)
        .where(
            BookstoreCheckin.id == row.id, BookstoreCheckin.member_id.is_(None), BookstoreCheckin.expires_at > now,
        )
        .values(
            member_entity_id=buyer.entity_id, member_id=buyer.member_id, claimed_at=now, expires_at=now + CHECKIN_LIFE)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        raise closed
    return buyer


def checkin_status(
    session: Session, entity_id: int, checkin_id: int, user_id: int, shop: str = BOOKSTORE
) -> tuple[str, BookstoreCheckin | None]:
    """waiting, ready ou expired. So para quem criou o codigo."""
    row = session.scalar(
        select(BookstoreCheckin).where(
            BookstoreCheckin.entity_id == entity_id, BookstoreCheckin.shop == shop, BookstoreCheckin.id == checkin_id,
            BookstoreCheckin.created_by_user_id == user_id, BookstoreCheckin.expires_at > _now(),
        ).execution_options(populate_existing=True)
    )
    return ("expired" if row is None else "waiting" if row.member_id is None else "ready"), row


def use_checkin(session: Session, entity_id: int, checkin_id: int, shop: str = BOOKSTORE) -> BookstoreCheckin:
    """O check-in confirmado, para uma venda nova."""
    sale = SHOPS[shop].sale
    if not SHOPS[shop].enabled(session, entity_id):
        raise CatalogError("O check-in foi desligado. Tire a pessoa da venda para continuar.")
    row = session.scalar(select(BookstoreCheckin).where(
        BookstoreCheckin.entity_id == entity_id, BookstoreCheckin.shop == shop, BookstoreCheckin.id == checkin_id,
        BookstoreCheckin.member_id.is_not(None), BookstoreCheckin.expires_at > _now(),
        ~select(sale.id).where(sale.entity_id == entity_id, sale.checkin_id == checkin_id).exists(),
    ))
    if row is None:
        raise CatalogError("O check-in já não serve. Tire a pessoa da venda e faça outro.")
    return row


# ###################################################################################
# (2) SALDO E VOUCHERS DE UMA PESSOA
# ###################################################################################
def _usable() -> tuple:
    return (
        BookstoreVoucher.used_at.is_(None), BookstoreVoucher.cancelled_at.is_(None),
        BookstoreVoucher.expires_at > _now(),
    )


def checkin_buyer(checkin: BookstoreCheckin) -> Buyer:
    return Buyer(checkin.member_entity_id, checkin.member_id)


def sale_buyer(sale: BookstoreSale) -> Buyer:
    return Buyer(sale.customer_entity_id, sale.customer_member_id)


def wallets(session: Session, store_id: int, buyers: Collection[Buyer]) -> dict[Buyer, Wallet]:
    found = {buyer: Wallet() for buyer in buyers}
    if not found:
        return found
    point, voucher = BookstorePoint, BookstoreVoucher
    for entity_id, member_id, points in session.execute(
        select(point.member_entity_id, point.member_id, func.sum(point.points))
        .where(point.entity_id == store_id, tuple_(point.member_entity_id, point.member_id).in_(found))
        .group_by(point.member_entity_id, point.member_id)
    ):
        found[Buyer(entity_id, member_id)].points = int(points)
    for row in session.scalars(
        select(voucher)
        .where(voucher.entity_id == store_id, tuple_(voucher.member_entity_id, voucher.member_id).in_(found), *_usable())
        .order_by(voucher.expires_at, voucher.id)
    ):
        found[Buyer(row.member_entity_id, row.member_id)].vouchers.append(row)
    return found


def wallet(session: Session, store_id: int, buyer: Buyer) -> Wallet:
    return wallets(session, store_id, [buyer])[buyer]


def use_voucher(session: Session, checkin: BookstoreCheckin, voucher_id: int, total: Decimal) -> BookstoreVoucher:
    """total: a venda ja com os descontos de quem vende."""
    row = session.scalar(select(BookstoreVoucher).where(
        BookstoreVoucher.entity_id == checkin.entity_id, BookstoreVoucher.id == voucher_id,
        BookstoreVoucher.member_entity_id == checkin.member_entity_id,
        BookstoreVoucher.member_id == checkin.member_id, *_usable(),
    ).execution_options(populate_existing=True))
    if row is None:
        raise CatalogError("Este voucher já não serve. Tire-o da venda para continuar.")
    if total < row.minimum:
        raise CatalogError(f"Este voucher precisa de uma compra de {row.minimum:.2f} €.".replace(".", ",", 1))
    row.used_at = _now()
    session.flush()
    return row


def voucher_shares(totals: Sequence[Decimal], amount: Decimal) -> list[Decimal]:
    """O voucher dividido pelas linhas, em proporcao. A soma da sempre o valor certo."""
    whole, done, before, shares = sum(totals, ZERO), ZERO, ZERO, []
    for total in totals:
        done += total
        until = (amount * done / whole).quantize(Decimal("0.01"), ROUND_FLOOR)
        shares.append(until - before)
        before = until
    return shares


# ###################################################################################
# (3) GANHAR E PERDER PONTOS
# ###################################################################################
def points_for(session: Session, entity_id: int, lines: Sequence[tuple[Decimal, int, int]]) -> int:
    """lines: o que se pagou, os exemplares e por quanto a campanha multiplica. Arredonda-se so no fim, para baixo."""
    rules = points_rules(session, entity_id)
    return int(sum(((total * rules.per_euro + books * rules.per_book) * factor for total, books, factor in lines), ZERO))


def _balance(session: Session, entity_id: int, buyer: Buyer) -> int:
    return wallet(session, entity_id, buyer).points


def _add(session: Session, entity_id: int, buyer: Buyer, kind: str, points: int, **origin: int) -> None:
    session.add(BookstorePoint(
        entity_id=entity_id, member_entity_id=buyer.entity_id, member_id=buyer.member_id, kind=kind, points=points,
        **origin,
    ))
    session.flush()


def _has(session: Session, sale: BookstoreSale, kind: str) -> bool:
    return session.scalar(select(BookstorePoint.id).where(
        BookstorePoint.entity_id == sale.entity_id, BookstorePoint.sale_id == sale.id, BookstorePoint.kind == kind,
    )) is not None


def earn_points(session: Session, sale: BookstoreSale) -> None:
    """Chama-se quando a venda fica toda paga. Repetir nao soma outra vez."""
    if not sale.points or sale.checkin_id is None or _has(session, sale, "earn"):
        return
    entity_id, buyer = sale.entity_id, sale_buyer(sale)
    _add(session, entity_id, buyer, "earn", sale.points, sale_id=sale.id)
    rules = points_rules(session, entity_id)
    # Desligado, uma divida antiga ainda da os seus pontos, mas nao saem vouchers.
    if not rules.enabled:
        return
    for _ in range(_balance(session, entity_id, buyer) // rules.voucher_points):
        last = session.scalar(select(func.max(BookstoreVoucher.number)).where(BookstoreVoucher.entity_id == entity_id))
        row = BookstoreVoucher(
            entity_id=entity_id, number=(last or 0) + 1, member_entity_id=buyer.entity_id,
            member_id=buyer.member_id, points=rules.voucher_points, amount=rules.voucher_value,
            minimum=rules.voucher_minimum, expires_at=_last_day(rules.voucher_days),
        )
        session.add(row)
        session.flush()
        _add(session, entity_id, buyer, "voucher", -row.points, voucher_id=row.id)


def undo_points(session: Session, sale: BookstoreSale) -> None:
    """Ao anular: devolve o voucher usado, tira os pontos e, se faltarem, cancela vouchers por usar."""
    if sale.voucher_id is not None:
        session.get(BookstoreVoucher, sale.voucher_id).used_at = None
        session.flush()
    if not _has(session, sale, "earn"):
        return
    entity_id, buyer = sale.entity_id, sale_buyer(sale)
    _add(session, entity_id, buyer, "earn_void", -sale.points, sale_id=sale.id)
    # O mais recente primeiro: e o que estes pontos deram.
    for row in sorted(wallet(session, entity_id, buyer).vouchers, key=lambda voucher: -voucher.id):
        if _balance(session, entity_id, buyer) >= 0:
            return
        row.cancelled_at = _now()
        _add(session, entity_id, buyer, "voucher_void", row.points, voucher_id=row.id)


__all__ = [
    "BOOKSTORE", "CANTEEN", "CLOSED", "QR_LIFE", "Wallet", "buyer_of_user", "checkin_buyer", "checkin_buyers",
    "checkin_identity", "checkin_status", "claim_checkin", "create_checkin", "earn_points", "find_checkin",
    "find_open_checkin", "points_for", "sale_buyer", "undo_points", "use_checkin", "use_voucher",
    "voucher_shares", "wallet", "wallets",
]
