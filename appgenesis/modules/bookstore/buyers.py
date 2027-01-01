"""Quem compra na loja: as pessoas da entidade da loja e as das entidades que ela serve.

docs/specs/livraria-entidades-v1.md. So a entidade Owner pode servir outras: quem vende ve o nome das pessoas delas.
links: a tabela das entidades que compram na loja. A Cantina usa a dela (CanteenBuyerEntity).
Nenhuma funcao faz commit.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import NamedTuple

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from appgenesis.domains.modules.permissions import ModuleAccessGranted, resolve_module_access
from appgenesis.models import BookstoreBuyerEntity, Entity
from appgenesis.modules.bookstore.catalog import CatalogError, lock_entity
from appgenesis.modules.menus import BOOKSTORE_MODULE_KEY


class Buyer(NamedTuple):
    """Uma pessoa. O numero dela repete-se entre entidades: sozinho nao diz quem e."""

    entity_id: int
    member_id: int


def has_store(session: Session, entity_id: int) -> bool:
    return isinstance(resolve_module_access(session, entity_id, BOOKSTORE_MODULE_KEY), ModuleAccessGranted)


def can_serve_others(session: Session, entity_id: int) -> bool:
    return session.get(Entity, entity_id).profile_scope == "owner"


def served_entities(session: Session, store_id: int, links: type = BookstoreBuyerEntity) -> list[int]:
    """As outras entidades que compram nesta loja."""
    if not can_serve_others(session, store_id):
        return []
    return list(session.scalars(
        select(links.buyer_entity_id).where(links.store_entity_id == store_id).order_by(links.buyer_entity_id)
    ))


def buyer_entities(session: Session, store_id: int, links: type = BookstoreBuyerEntity) -> list[int]:
    """As entidades cujas pessoas compram aqui. A da loja vem primeiro."""
    return [store_id, *served_entities(session, store_id, links)]


def store_of(session: Session, entity_id: int) -> int | None:
    """A loja das pessoas desta entidade: a propria ou, sem ela, a que serve a entidade."""
    if has_store(session, entity_id):
        return entity_id
    store_id = session.scalar(
        select(BookstoreBuyerEntity.store_entity_id).where(BookstoreBuyerEntity.buyer_entity_id == entity_id))
    if store_id is None or not can_serve_others(session, store_id) or not has_store(session, store_id):
        return None
    return store_id


def entity_choices(session: Session, store_id: int, links: type = BookstoreBuyerEntity) -> list[Entity]:
    """As entidades que se podem escolher: as ativas e as que ja compram aqui, por numero."""
    return list(session.scalars(
        select(Entity).where(
            Entity.id != store_id,
            Entity.is_active.is_(True) | Entity.id.in_(served_entities(session, store_id, links)))
        .order_by(Entity.entity_number)
    ))


def _check_single_store(session: Session, store_id: int, wanted: Collection[Entity]) -> None:
    """Na Livraria uma entidade compra numa so loja: a app mostra os pontos e as campanhas dessa."""
    for entity in wanted:
        if has_store(session, entity.id):
            raise CatalogError(f"{entity.name} tem a sua própria livraria.")
    taken = session.scalar(
        select(Entity.name).join(BookstoreBuyerEntity, BookstoreBuyerEntity.buyer_entity_id == Entity.id)
        .where(Entity.id.in_([entity.id for entity in wanted]), BookstoreBuyerEntity.store_entity_id != store_id).limit(1))
    if taken is not None:
        raise CatalogError(f"{taken} já compra noutra loja.")


def save_served_entities(
    session: Session, store_id: int, numbers: Collection[str], links: type = BookstoreBuyerEntity
) -> None:
    """numbers: os numeros das entidades. Tirar uma nao apaga vendas, dividas nem pontos das pessoas dela."""
    lock_entity(session, store_id)
    if not can_serve_others(session, store_id):
        raise CatalogError("Só a entidade Owner pode vender a pessoas de outras entidades.")
    choices = {str(row.entity_number): row for row in entity_choices(session, store_id, links)}
    if any(number not in choices for number in numbers):
        raise CatalogError("Escolha entidades da lista.")
    wanted = {choices[number].id for number in numbers}
    if links is BookstoreBuyerEntity:
        _check_single_store(session, store_id, [choices[number] for number in numbers])
    current = set(served_entities(session, store_id, links))
    session.execute(delete(links).where(
        links.store_entity_id == store_id, links.buyer_entity_id.in_(current - wanted)))
    session.add_all(links(store_entity_id=store_id, buyer_entity_id=entity_id) for entity_id in wanted - current)
    session.flush()


def leave_store(session: Session, entity_id: int) -> None:
    """A entidade passa a ter a sua livraria: deixa de comprar na de outra. Nada do que la ficou gravado muda."""
    session.execute(delete(BookstoreBuyerEntity).where(BookstoreBuyerEntity.buyer_entity_id == entity_id))


__all__ = [
    "Buyer", "buyer_entities", "can_serve_others", "entity_choices", "has_store", "leave_store", "save_served_entities",
    "served_entities", "store_of",
]
