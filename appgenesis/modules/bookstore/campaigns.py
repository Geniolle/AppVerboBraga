"""Campanhas da Livraria: descontos, pontos a multiplicar e avisos. docs/specs/livraria-campanhas-v1.md

Uma campanha esta em vigor do primeiro ao ultimo dia, em dias de Lisboa. Duas campanhas no mesmo livro nunca se
somam: vale a maior. Nenhuma funcao faz commit.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import BookstoreCampaign, BookstoreList
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, delete_inactive, lock_entity
from appgenesis.modules.bookstore.purchases import today
from appgenesis.modules.bookstore.settings import points_rules

DISCOUNT, POINTS, NOTICE = "discount", "points", "notice"
MAX_MESSAGE = 300
ZERO = Decimal("0")


@dataclass(frozen=True)
class CampaignInput:
    """O que vem do formulario, ainda em texto."""

    name: str = ""
    message: str = ""
    kind: str = DISCOUNT
    value: str = ""
    category_id: str = ""
    only_checkin: bool = False
    starts_on: str = ""
    ends_on: str = ""
    is_active: bool = True


# ###################################################################################
# (1) LEITURA
# ###################################################################################
def list_campaigns(session: Session, entity_id: int) -> list[BookstoreCampaign]:
    """A que acaba mais tarde primeiro."""
    return list(session.scalars(
        select(BookstoreCampaign).where(BookstoreCampaign.entity_id == entity_id)
        .order_by(BookstoreCampaign.ends_on.desc(), BookstoreCampaign.id.desc())
    ))


def get_campaign(session: Session, entity_id: int, campaign_id: int | None) -> BookstoreCampaign:
    row = session.scalar(select(BookstoreCampaign).where(
        BookstoreCampaign.entity_id == entity_id, BookstoreCampaign.id == campaign_id))
    if row is None:
        raise CatalogError("Esta campanha já não existe.")
    return row


def needs_checkin(row: BookstoreCampaign) -> bool:
    """So quem faz check-in ganha pontos."""
    return row.only_checkin or row.kind == POINTS


def current_campaigns(session: Session, entity_id: int) -> list[BookstoreCampaign]:
    """As que valem hoje. Com o check-in desligado, as que dependem dele nao valem."""
    day = today()
    rows = session.scalars(
        select(BookstoreCampaign).where(
            BookstoreCampaign.entity_id == entity_id, BookstoreCampaign.is_active.is_(True),
            BookstoreCampaign.starts_on <= day, BookstoreCampaign.ends_on >= day,
        ).order_by(BookstoreCampaign.ends_on, BookstoreCampaign.id).execution_options(populate_existing=True)
    ).all()
    checkin = points_rules(session, entity_id).enabled
    return [row for row in rows if checkin or not needs_checkin(row)]


def phase(row: BookstoreCampaign, checkin: bool) -> str:
    """O estado que se mostra na lista."""
    day = today()
    if not row.is_active:
        return "Inativa"
    if row.ends_on < day:
        return "Terminada"
    if not checkin and needs_checkin(row):
        return "Check-in desligado"
    return "Agendada" if row.starts_on > day else "A decorrer"


def _covers(row: BookstoreCampaign, category_id: int | None) -> bool:
    return row.category_id is None or row.category_id == category_id


def best_discount(rows: Sequence[BookstoreCampaign], category_id: int | None, checkin: bool) -> tuple[Decimal, str]:
    """A percentagem e o nome da campanha que vale para um livro desta categoria. Sem campanha, zero."""
    found = [row for row in rows if row.kind == DISCOUNT and _covers(row, category_id)
             and (checkin or not row.only_checkin)]
    best = max(found, key=lambda row: row.value, default=None)
    return (best.value, best.name) if best else (ZERO, "")


def points_factor(rows: Sequence[BookstoreCampaign], category_id: int | None) -> int:
    return max((int(row.value) for row in rows if row.kind == POINTS and _covers(row, category_id)), default=1)


def describe(session: Session, row: BookstoreCampaign) -> str:
    """O que a campanha da, numa frase. Um aviso so tem a mensagem."""
    if row.kind == NOTICE:
        return ""
    # Direto e nao de uma copia: a categoria pode ter mudado de nome.
    category = session.get(BookstoreList, row.category_id) if row.category_id else None
    where = f" em {category.name}" if category else ""
    if row.kind == POINTS:
        return f"{int(row.value)} vezes os pontos{where}"
    percent = f"{row.value.normalize():f}".replace(".", ",")
    return f"{percent} % de desconto{where}{', com check-in' if row.only_checkin else ''}"


# ###################################################################################
# (2) GRAVACAO
# ###################################################################################
def _day(value: str, label: str) -> date:
    try:
        return date.fromisoformat(str(value or "").strip())
    except ValueError as error:
        raise CatalogError(f"{label}: indique uma data.") from error


def _value(kind: str, value: str) -> Decimal | None:
    clean = str(value or "").replace("%", "").strip().replace(",", ".")
    if kind == NOTICE:
        return None
    if kind == POINTS:
        if not re.fullmatch(r"[0-9]{1,2}", clean) or not 2 <= int(clean) <= 10:
            raise CatalogError("Multiplicar os pontos por: indique um número inteiro de 2 a 10.")
    elif not re.fullmatch(r"[0-9]{1,2}(\.[0-9]{1,2})?", clean) or not Decimal(clean):
        raise CatalogError("O desconto tem de ser uma percentagem acima de 0 e abaixo de 100.")
    return Decimal(clean)


def _category(session: Session, entity_id: int, value: str, current_id: int | None) -> int | None:
    clean = str(value or "").strip()
    if not clean:
        return None
    row = session.scalar(select(BookstoreList).where(
        BookstoreList.entity_id == entity_id, BookstoreList.kind == "category", BookstoreList.id == int(clean),
    )) if re.fullmatch(r"[0-9]{1,9}", clean) else None
    # Uma categoria inativa so se mantem em quem ja a tinha.
    if row is None or not (row.is_active or row.id == current_id):
        raise CatalogError("Escolha uma categoria da lista.")
    return row.id


def save_campaign(
    session: Session, entity_id: int, data: CampaignInput, campaign_id: int | None = None
) -> BookstoreCampaign:
    """Cria (sem id) ou altera. Uma venda ja feita guarda o desconto e o nome desse dia."""
    name = clean_text(data.name, 80, "Nome")
    if not name:
        raise CatalogError("Indique o nome.")
    message = clean_text(data.message, MAX_MESSAGE, "Mensagem") or None
    if data.kind not in (DISCOUNT, POINTS, NOTICE):
        raise CatalogError("Escolha o tipo da campanha.")
    if data.kind == NOTICE and message is None:
        raise CatalogError("Um aviso precisa da mensagem.")
    value = _value(data.kind, data.value)
    starts_on, ends_on = _day(data.starts_on, "Primeiro dia"), _day(data.ends_on, "Último dia")
    if ends_on < starts_on:
        raise CatalogError("O último dia não pode ser antes do primeiro.")
    lock_entity(session, entity_id)
    row = get_campaign(session, entity_id, campaign_id) if campaign_id is not None else None
    category_id = None if data.kind == NOTICE else _category(
        session, entity_id, data.category_id, row.category_id if row else None)
    if row is None:
        row = BookstoreCampaign(entity_id=entity_id)
        session.add(row)
    row.name, row.message, row.kind, row.value, row.category_id = name, message, data.kind, value, category_id
    row.only_checkin = data.only_checkin and data.kind == DISCOUNT
    row.starts_on, row.ends_on, row.is_active = starts_on, ends_on, data.is_active
    session.flush()
    return row


def delete_campaign(session: Session, entity_id: int, campaign_id: int | None) -> None:
    lock_entity(session, entity_id)
    delete_inactive(session, get_campaign(session, entity_id, campaign_id), "Esta campanha não se pode eliminar.")


__all__ = [
    "CampaignInput", "DISCOUNT", "MAX_MESSAGE", "NOTICE", "POINTS", "best_discount", "current_campaigns",
    "delete_campaign", "describe", "get_campaign", "list_campaigns", "phase", "points_factor", "save_campaign",
]
