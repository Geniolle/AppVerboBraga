"""Cliente de uma venda a credito. docs/specs/livraria-pos-v1.md

Ou uma pessoa da entidade, de que a venda guarda so a ligacao, ou um nome e um telefone.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import BookstoreSale, EntityMember
from appgenesis.modules.bookstore.catalog import CatalogError, clean_text, sort_key
from appgenesis.services.support_account import is_support_account_email

MAX_RESULTS = 10
MIN_SEARCH = 2
# Um numero portugues tem 9 algarismos: +351 912 345 678 e 912345678 sao o mesmo telefone.
PHONE_DIGITS = 9
MIN_PHONE_DIGITS = 6


@dataclass(frozen=True)
class CustomerInput:
    """member_id, ou name e phone. Nunca os dois."""

    member_id: int | None = None
    name: str = ""
    phone: str = ""


@dataclass(frozen=True)
class FoundCustomer:
    """phone so vem inteiro quando nao e uma pessoa dos Contactos."""

    key: tuple[str, str]
    member_id: int | None
    name: str
    phone: str


def _digits(text: str | None) -> str:
    return re.sub(r"\D", "", text or "")


def _phone_key(phone: str | None) -> tuple[str, str]:
    return ("phone", _digits(phone)[-PHONE_DIGITS:])


def customer_key(sale: BookstoreSale) -> tuple[str, str]:
    """Junta as dividas da mesma pessoa."""
    if sale.customer_member_id is not None:
        return ("member", str(sale.customer_member_id))
    return _phone_key(sale.customer_phone)


# ###################################################################################
# (1) GRAVAR NA VENDA
# ###################################################################################
def customer_fields(customer: CustomerInput | None) -> tuple[int | None, str | None, str | None]:
    """O que a venda guarda: pessoa, nome e telefone."""
    if customer is None:
        return None, None, None
    if customer.member_id is not None:
        return customer.member_id, None, None
    name, phone = clean_text(customer.name, 150, "Nome"), clean_text(customer.phone, 40, "Telefone")
    return None, name or None, phone or None


def check_customer(session: Session, entity_id: int, customer: CustomerInput | None) -> None:
    member_id, name, phone = customer_fields(customer)
    if member_id is not None:
        found = session.execute(select(EntityMember.email).where(
            EntityMember.entity_id == entity_id, EntityMember.id == member_id, EntityMember.deleted_at.is_(None)
        )).first()
        if found is None or is_support_account_email(found.email):
            raise CatalogError("Esta pessoa já não está nos Contactos. Escolha outra.")
    elif not name or not MIN_PHONE_DIGITS <= len(_digits(phone)) <= 15:
        raise CatalogError("Uma venda a crédito precisa de um cliente: uma pessoa dos Contactos, ou nome e telefone.")


# ###################################################################################
# (2) LEITURA
# ###################################################################################
def member_names(session: Session, entity_id: int, member_ids: Iterable[int]) -> dict[int, str]:
    """O nome de cada pessoa, mesmo que ja tenha saido dos Contactos."""
    wanted = set(member_ids)
    names = dict(session.execute(select(EntityMember.id, EntityMember.full_name).where(
        EntityMember.entity_id == entity_id, EntityMember.id.in_(wanted))).all()) if wanted else {}
    return {member_id: names.get(member_id) or "Sem nome" for member_id in wanted}


def customer_names(session: Session, sales: Iterable[BookstoreSale]) -> dict[int, str]:
    """O nome de cada cliente, por id da venda. Quem saiu dos Contactos continua a dever: o nome le-se na mesma."""
    rows = [sale for sale in sales if sale.customer_member_id is not None or sale.customer_name]
    wanted = {(sale.entity_id, sale.customer_member_id) for sale in rows if sale.customer_member_id is not None}
    names = {(entity_id, member_id): name for entity_id, member_id, name in session.execute(
        select(EntityMember.entity_id, EntityMember.id, EntityMember.full_name).where(
            EntityMember.entity_id.in_({entity_id for entity_id, _ in wanted}),
            EntityMember.id.in_({member_id for _, member_id in wanted}),
        )
    )} if wanted else {}
    return {
        sale.id: sale.customer_name or names.get((sale.entity_id, sale.customer_member_id)) or "Sem nome"
        for sale in rows
    }


def search_customers(session: Session, entity_id: int, text: str) -> list[FoundCustomer]:
    """Pelo nome ou pelo telefone: pessoas dos Contactos e quem ja comprou a credito so com nome e telefone."""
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
    for member_id, name, phone, email in session.execute(
        select(EntityMember.id, EntityMember.full_name, EntityMember.primary_phone, EntityMember.email)
        .where(EntityMember.entity_id == entity_id, EntityMember.deleted_at.is_(None))
    ):
        if name and matches(name, phone) and not is_support_account_email(email):
            # So o fim do telefone, para distinguir duas pessoas com o mesmo nome.
            hint = f"…{_digits(phone)[-3:]}" if _digits(phone) else ""
            key = ("member", str(member_id))
            found[(*key, "")] = FoundCustomer(key, member_id, name, hint)
    for name, phone in session.execute(
        select(BookstoreSale.customer_name, BookstoreSale.customer_phone)
        .where(BookstoreSale.entity_id == entity_id, BookstoreSale.customer_name.is_not(None)).distinct()
    ):
        if matches(name, phone):
            key = _phone_key(phone)
            found.setdefault((*key, sort_key(name)), FoundCustomer(key, None, name, phone or ""))
    return sorted(found.values(), key=lambda row: sort_key(row.name))[:MAX_RESULTS]


__all__ = [
    "CustomerInput", "FoundCustomer", "check_customer", "customer_fields", "customer_key", "customer_names",
    "member_names", "search_customers",
]
