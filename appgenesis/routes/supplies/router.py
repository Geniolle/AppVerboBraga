"""Ecras do modulo Mercadorias. docs/specs/mercadorias-v1.md

Cada ecra tem o seu ficheiro e valida o acesso em access.open_menu, o mesmo da Livraria e da Cantina.
"""

from __future__ import annotations

from fastapi import APIRouter

from appgenesis.routes.supplies import movements, products, reports

router = APIRouter(tags=["mercadorias"])
for screen in (products, movements, reports):
    router.include_router(screen.router)


__all__ = ["router"]
