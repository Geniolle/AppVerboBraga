"""Ecras do modulo Livraria. docs/specs/livraria-pos-v1.md

Cada ecra tem o seu ficheiro e valida o acesso em access.open_menu.
"""

from __future__ import annotations

from fastapi import APIRouter

from appgenesis.routes.bookstore import book_scan, book_search, cash, catalog, checkin, importing, pos, reports, stock

router = APIRouter(tags=["livraria"])
for screen in (catalog, book_search, book_scan, importing, stock, pos, checkin, cash, reports):
    router.include_router(screen.router)


__all__ = ["router"]
