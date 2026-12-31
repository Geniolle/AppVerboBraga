"""Scanner do Catalogo: recebe as fotografias e devolve os valores para o formulario. Nada fica gravado."""

from __future__ import annotations

import base64
from difflib import get_close_matches
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models import BookstoreProduct
from appgenesis.modules.bookstore import book_scan as service
from appgenesis.modules.bookstore.catalog import (
    NEW_PREFIX, CatalogError, list_items, list_products, proper_name, sort_key,
)
from appgenesis.modules.bookstore.covers import MAX_MB
from appgenesis.routes.bookstore.access import open_menu
from appgenesis.routes.bookstore.catalog import BOOKS_TAB, MENU_KEY, ROUTE, SCAN_ROUTE
from appgenesis.services.access_actions import ACTION_CRIAR

router = APIRouter()

SIMILAR = 0.7


def _answer(content: dict[str, Any], status_code: int = 200) -> Response:
    return JSONResponse(content, status_code=status_code, headers={"Cache-Control": "no-store"})


def _refusal(request: Request) -> tuple[Response | None, int]:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return _answer({"error": "A sessão terminou ou já não tem acesso. Recarregue a página."}, 403), 0
        if ACTION_CRIAR not in access.actions:
            return _answer({"error": "Não tem permissão para esta ação."}, 403), 0
        return None, access.entity_id


# ###################################################################################
# (1) COMPARAR COM O CATALOGO DA ENTIDADE
# ###################################################################################
def _choice(session: Session, entity_id: int, kind: str, name: str, notes: list[str]) -> dict[str, Any] | None:
    """O valor da lista com este nome ou, se nao existir, um novo com o mais parecido como sugestao."""
    if not name:
        return None
    items = list_items(session, entity_id, kind)
    same = next((item for item in items if sort_key(item.name) == sort_key(name)), None)
    if same is not None:
        if same.is_active:
            return {"value": str(same.id)}
        notes.append(f"{same.name} está nos inativos. Escolha outro valor ou ative-o.")
        return None
    name = proper_name(name)
    active = {sort_key(item.name): item for item in items if item.is_active}
    close = [active[key] for key in get_close_matches(sort_key(name), list(active), n=1, cutoff=SIMILAR)]
    return {
        "value": f"{NEW_PREFIX}{name}", "label": name,
        "similar": {"value": str(close[0].id), "label": close[0].name} if close else None,
    }


def _link(row: BookstoreProduct) -> dict[str, str]:
    state = "" if row.is_active else " (inativo)"
    return {
        "url": f"{ROUTE}?{urlencode({'tab': BOOKS_TAB, 'editar': row.number})}",
        "label": f"{row.number}, {row.title}{state}",
    }


def _values(session: Session, entity_id: int, book: service.ScannedBook) -> dict[str, Any]:
    codes = {*book.isbns, book.barcode} - {""}
    products = list_products(session, entity_id)
    existing = next((row for row in products if {row.isbn, row.barcode} & codes), None)
    if existing is not None:
        return {"existing": _link(existing)}
    notes: list[str] = []
    if len(book.isbns) > 1:
        notes.append(f"O livro tem mais do que um ISBN: {', '.join(book.isbns)}. Escreva o certo.")
    if book.bad_code:
        notes.append("O número do código de barras não ficou legível. Confirme-o na contracapa.")
    same_title = next((row for row in products if book.title and sort_key(row.title) == sort_key(book.title)), None)
    return {
        "existing": None,
        "sameTitle": _link(same_title) if same_title else None,
        "titulo": book.title,
        "isbn": book.isbns[0] if len(book.isbns) == 1 else "",
        "codigo_barras": book.barcode,
        "autor": _choice(session, entity_id, "author", book.author, notes),
        "editora": _choice(session, entity_id, "publisher", book.publisher, notes),
        "capa": f"data:image/webp;base64,{base64.b64encode(book.cover).decode('ascii')}",
        "notes": notes,
    }


# ###################################################################################
# (2) LER AS FOTOGRAFIAS
# ###################################################################################
@router.post(SCAN_ROUTE, name=f"{MENU_KEY}_scanner")
def scan_book(
    request: Request, capa: UploadFile | None = File(None), contracapa: UploadFile | None = File(None),
) -> Response:
    # A ligacao a base de dados fecha antes do pedido ao servico, que pode demorar.
    refusal, entity_id = _refusal(request)
    if refusal is not None:
        return refusal
    limit = MAX_MB * 1024 * 1024 + 1
    front = capa.file.read(limit) if capa else b""
    back = contracapa.file.read(limit) if contracapa else b""
    if not front:
        return _answer({"error": "Tire primeiro a fotografia da capa."}, 422)
    try:
        book = service.scan(front, back or None)
    except (service.ScanError, CatalogError) as error:
        return _answer({"error": str(error)}, 422)
    with SessionLocal() as session:
        return _answer(_values(session, entity_id, book))


__all__ = ["router"]
