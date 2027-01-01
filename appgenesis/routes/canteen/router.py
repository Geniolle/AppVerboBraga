"""Ecras do modulo Cantina. docs/specs/cantina-pos-v1.md

Cada ecra tem o seu ficheiro e valida o acesso em access.open_menu, o mesmo da Livraria.
"""

from __future__ import annotations

from fastapi import APIRouter

from appgenesis.routes.canteen import cash, catalog, importing, pos, reports, stock

router = APIRouter(tags=["cantina"])
for screen in (catalog, importing, stock, pos, cash, reports):
    router.include_router(screen.router)


__all__ = ["router"]
