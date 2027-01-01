"""Catálogo da Livraria no app: só leitura, com as mesmas regras de acesso do site (menu livraria_catalogo).

Sem internet não há pesquisa. Erros no formato do app (`MobileRoute`).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from appgenesis.db.session import SessionLocal
from appgenesis.models.bookstore import BOOK_LIST_KINDS
from appgenesis.modules.bookstore import catalog
from appgenesis.routes.bookstore.access import access_for
from appgenesis.routes.bookstore.pos import _cents
from appgenesis.routes.mobile_routes import MOBILE_API_PREFIX, MobileRoute, require_actor
from appgenesis.services.access_actions import ACTION_EXIBIR
from appgenesis.services.request_cache import request_cache

router = APIRouter(prefix=f"{MOBILE_API_PREFIX}/bookstore/catalogo", tags=["mobile"], route_class=MobileRoute)

MENU_KEY = "livraria_catalogo"
NO_PERMISSION = "Não tem permissão para ver o catálogo."


def _availability(stock: int, minimum: int) -> tuple[str, str]:
    if stock <= 0:
        return "out", "Esgotado"
    if stock <= minimum:
        return "low", "Repor"
    return "ok", "Disponível"


@router.get("")
def mobile_catalog(request: Request) -> dict[str, Any]:
    with request_cache(), SessionLocal() as session:
        actor = require_actor(request, session)
        user = {"id": actor.user_id, "full_name": actor.full_name, "login_email": actor.login_email,
                "entity_user_id": actor.entity_user_id}
        access = access_for(session, user, actor.entity_id, MENU_KEY)
        if ACTION_EXIBIR not in access.actions:
            raise HTTPException(403, detail={"code": "PEDIDO_RECUSADO", "message": NO_PERMISSION})
        names = {
            kind: {row.id: row.name for row in catalog.list_items(session, actor.entity_id, kind)}
            for kind in BOOK_LIST_KINDS
        }
        books = []
        for row in catalog.list_products(session, actor.entity_id):
            if not row.is_active:
                continue
            availability, label = _availability(row.stock_quantity, row.min_stock)
            books.append({
                "number": row.number, "title": row.title, "price": _cents(row.price),
                "stock": row.stock_quantity, "availability": availability, "availability_label": label,
                "author": names["author"].get(row.author_id, ""),
                "publisher": names["publisher"].get(row.publisher_id, ""),
                "category": names["category"].get(row.category_id, ""),
                "cover": row.cover_path or "",
                "codes": [code for code in (row.isbn, row.barcode) if code],
            })
        return {"books": books}
