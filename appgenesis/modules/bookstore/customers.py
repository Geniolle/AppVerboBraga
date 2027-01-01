"""Cliente de uma venda a credito. docs/specs/livraria-pos-v1.md

Ou uma pessoa das entidades que compram na loja, de que a venda guarda so a ligacao, ou um nome e um telefone.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from appgenesis.models import BookstoreBuyerEntity, BookstoreSale, Entity, EntityMember
from appgenesis.modules.bookstore.buyers import Buyer, buyer_entities
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, sort_key
from appgenesis.services.support_account import is_support_account_email

MAX_RESULTS = 10
MIN_SEARCH = 2
# Um numero portugues tem 9 algarismos: +351 912 345 678 e 912345678 sao o mesmo telefone.
PHONE_DIGITS = 9
MIN_PHONE_DIGITS = 6


@dataclass(frozen=True)
class CustomerInput:
    """buyer, ou name e phone. Nunca os dois."""

    buyer: Buyer | None = None
    name: str = ""
    phone: str = ""


@dataclass(frozen=True)
class FoundCustomer:
    """phone so vem inteiro quando nao e uma pessoa dos Contactos. place: onde esta a pessoa."""

    key: tuple[str, str]
    buyer: Buyer | None
    name: str
    phone: str
    place: str = ""


def _digits(text: str | None) -> str:
    return re.sub(r"\D", "", text or "")


def _phone_key(phone: str | None) -> tuple[str, str]:
    return ("phone", _digits(phone)[-PHONE_DIGITS:])


def buyer_key(buyer: Buyer) -> tuple[str, str]:
    return ("member", f"{buyer.entity_id}:{buyer.member_id}")


def customer_key(sale: BookstoreSale) -> tuple[str, str]:
    """Junta as dividas da mesma pessoa."""
    if sale.customer_member_id is not None:
        return buyer_key(Buyer(sale.customer_entity_id, sale.customer_member_id))
    return _phone_key(sale.customer_phone)


# ###################################################################################
# (1) GRAVAR NA VENDA
# ###################################################################################
def customer_fields(customer: CustomerInput | None) -> tuple[int | None, int | None, str | None, str | None]:
    """O que a venda guarda: entidade da pessoa, pessoa, nome e telefone."""
    if customer is None:
        return None, None, None, None
    if customer.buyer is not None:
        return *customer.buyer, None, None
    name, phone = clean_text(customer.name, 150, "Nome"), clean_text(customer.phone, 40, "Telefone")
    return None, None, name or None, phone or None


def check_customer(
    session: Session, entity_id: int, customer: CustomerInput | None, links: type = BookstoreBuyerEntity
) -> None:
    person_entity_id, member_id, name, phone = customer_fields(customer)
    if member_id is not None:
        found = session.execute(select(EntityMember.email).where(
            EntityMember.entity_id == person_entity_id, EntityMember.id == member_id, EntityMember.deleted_at.is_(None)
        )).first() if person_entity_id in buyer_entities(session, entity_id, links) else None
        if found is None or is_support_account_email(found.email):
            raise CatalogError("Esta pessoa já não está nos Contactos. Escolha outra.")
    elif not name or not MIN_PHONE_DIGITS <= len(_digits(phone)) <= 15:
        raise CatalogError("Uma venda a crédito precisa de um cliente: uma pessoa dos Contactos, ou nome e telefone.")


# ###################################################################################
# (2) LEITURA
# ###################################################################################
def buyer_names(session: Session, buyers: Iterable[Buyer]) -> dict[Buyer, str]:
    """O nome de cada pessoa, mesmo que ja tenha saido dos Contactos."""
    wanted = set(buyers)
    names = {Buyer(entity_id, member_id): name for entity_id, member_id, name in session.execute(
        select(EntityMember.entity_id, EntityMember.id, EntityMember.full_name)
        .where(tuple_(EntityMember.entity_id, EntityMember.id).in_(wanted))
    )} if wanted else {}
    return {buyer: names.get(buyer) or "Sem nome" for buyer in wanted}


def customer_names(session: Session, sales: Iterable[BookstoreSale]) -> dict[int, str]:
    """O nome de cada cliente, por id da venda. Quem saiu dos Contactos continua a dever: o nome le-se na mesma."""
    rows = {
        sale.id: (Buyer(sale.customer_entity_id, sale.customer_member_id), sale.customer_name)
        for sale in sales if sale.customer_member_id is not None or sale.customer_name
    }
    names = buyer_names(session, (buyer for buyer, name in rows.values() if not name))
    return {sale_id: name or names[buyer] for sale_id, (buyer, name) in rows.items()}


def search_customers(
    session: Session, entity_id: int, text: str, sale: type = BookstoreSale, links: type = BookstoreBuyerEntity
) -> list[FoundCustomer]:
    """Pelo nome ou pelo telefone: pessoas dos Contactos e quem ja comprou a credito so com nome e telefone.

    sale e links: as vendas da loja e as entidades que compram nela. A Cantina usa as dela.
    """
    words, digits = sort_key(text).split(), _digits(text)
    by_phone = len(digits) >= MIN_PHONE_DIGITS
    if len("".join(words)) < MIN_SEARCH:
        return []

    def matches(name: str, phone: str | None) -> bool:
        if by_phone:
            return _phone_key(phone) == _phone_key(digits)
        folded = sort_key(name)
        return all(word in folded for word in words)

    found: dict[tuple[str, str, str], FoundCustomer] = {}
    for person_entity_id, member_id, name, phone, email, place in session.execute(
        select(
            EntityMember.entity_id, EntityMember.id, EntityMember.full_name, EntityMember.primary_phone,
            EntityMember.email, Entity.name,
        )
        .join(Entity, Entity.id == EntityMember.entity_id)
        .where(EntityMember.entity_id.in_(buyer_entities(session, entity_id, links)), EntityMember.deleted_at.is_(None))
    ):
        if name and matches(name, phone) and not is_support_account_email(email):
            # So o fim do telefone, para distinguir duas pessoas com o mesmo nome.
            hint = f"…{_digits(phone)[-3:]}" if _digits(phone) else ""
            buyer = Buyer(person_entity_id, member_id)
            found[(*buyer_key(buyer), "")] = FoundCustomer(
                buyer_key(buyer), buyer, name, hint, "Contactos" if person_entity_id == entity_id else place)
    for name, phone in session.execute(
        select(sale.customer_name, sale.customer_phone)
        .where(sale.entity_id == entity_id, sale.customer_name.is_not(None)).distinct()
    ):
        if matches(name, phone):
            key = _phone_key(phone)
            found.setdefault((*key, sort_key(name)), FoundCustomer(key, None, name, phone or ""))
    return sorted(found.values(), key=lambda row: sort_key(row.name))[:MAX_RESULTS]


__all__ = [
    "CustomerInput", "FoundCustomer", "buyer_key", "buyer_names", "check_customer", "customer_fields", "customer_key",
    "customer_names", "search_customers",
]
