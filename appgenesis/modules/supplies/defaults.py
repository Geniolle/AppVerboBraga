"""Com que comeca uma entidade que liga o modulo Mercadorias. Muda-se depois no ecra Produtos."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.models import SuppliesList, SuppliesSettings

DEFAULT_LISTS = {
    "category": ("Cabaz", "Material de uso ou consumo"),
    "exit_reason": ("Cabaz", "Limpeza", "Ceia", "Estragado ou fora de prazo"),
}


def seed_defaults(session: Session, entity_id: int) -> None:
    """So cria o que falta: uma lista que ja tem linhas, mesmo inativas, fica como esta."""
    if session.get(SuppliesSettings, entity_id) is None:
        session.add(SuppliesSettings(entity_id=entity_id))
    for kind, names in DEFAULT_LISTS.items():
        if session.scalar(select(SuppliesList.id).where(
                SuppliesList.entity_id == entity_id, SuppliesList.kind == kind).limit(1)) is None:
            session.add_all([SuppliesList(entity_id=entity_id, kind=kind, name=name) for name in names])
    session.flush()


__all__ = ["DEFAULT_LISTS", "seed_defaults"]
