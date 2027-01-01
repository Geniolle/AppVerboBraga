"""Procurar o ISBN e a capa de um livro no site de um fornecedor, a partir do formulario do Catalogo.

Nada fica gravado: o formulario recebe os valores e a pessoa carrega em Guardar.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from itsdangerous import BadData, URLSafeTimedSerializer

from appgenesis.config.settings import settings
from appgenesis.db.session import SessionLocal
from appgenesis.modules.bookstore import store_search
from appgenesis.modules.bookstore.catalog import CatalogError, get_item
from appgenesis.modules.bookstore.covers import MAX_MB, cover_bytes
from appgenesis.modules.bookstore.web_fetch import FetchError, fetch
from appgenesis.routes.bookstore.access import MenuAccess, open_menu
from appgenesis.routes.bookstore.catalog import MENU_KEY, SEARCH_ROUTE
from appgenesis.routes.bookstore.values import record_key
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EDITAR

router = APIRouter()

COVER_ROUTE = f"{SEARCH_ROUTE}/capa"
COVER_SECONDS = 15.0
TOKEN_SECONDS = 1800
# So se abre uma imagem que a pesquisa encontrou: o endereco vai assinado, nunca em claro para o servidor abrir.
_signer = URLSafeTimedSerializer(settings.APP_SECRET_KEY, salt="livraria-capa-v1")


def _answer(content: dict[str, Any], status_code: int = 200) -> Response:
    return JSONResponse(content, status_code=status_code, headers={"Cache-Control": "no-store"})


def _refusal(access: MenuAccess | Response) -> Response | None:
    if isinstance(access, Response):
        return _answer({"error": "A sessão terminou ou já não tem acesso. Recarregue a página."}, 403)
    if not {ACTION_CRIAR, ACTION_EDITAR} & access.actions:
        return _answer({"error": "Não tem permissão para esta ação."}, 403)
    return None


@router.get(SEARCH_ROUTE, name=f"{MENU_KEY}_procurar")
def search_book(request: Request, fornecedor: str = "", titulo: str = "") -> Response:
    # A ligacao a base de dados fecha antes de ir ao site, que pode demorar.
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        refusal = _refusal(access)
        if refusal is not None:
            return refusal
        entity_id = access.entity_id
        try:
            supplier = get_item(session, entity_id, "supplier", record_key(fornecedor) or 0)
        except CatalogError as error:
            return _answer({"error": str(error)}, 404)
        website = supplier.website if supplier.is_active else None
    if not website:
        return _answer({"error": "Este fornecedor não tem site."}, 422)
    try:
        found, incomplete = store_search.search(website, titulo[:255])
    except store_search.SearchError as error:
        return _answer({"error": str(error)}, 422)
    return _answer({
        "incomplete": incomplete,
        "results": [
            {
                "title": item.title, "isbns": item.isbns,
                "cover": _signer.dumps([entity_id, item.image]) if item.image else "",
            }
            for item in found
        ]
    })


def cover_token(entity_id: int, url: str) -> str:
    """Assinatura da capa encontrada, para o app a pedir sem ver o endereco do site."""
    return _signer.dumps([entity_id, url])


def load_cover(entity_id: int, token: str) -> bytes:
    """A capa da pesquisa, em webp. Erro se o token nao for desta entidade ou tiver expirado."""
    try:
        owner, url = _signer.loads(token, max_age=TOKEN_SECONDS)
    except BadData:
        owner, url = 0, ""
    if owner != entity_id:
        raise CatalogError("Procure outra vez.")
    content, _ = fetch(url, max_bytes=MAX_MB * 1024 * 1024, deadline=time.monotonic() + COVER_SECONDS)
    return cover_bytes(content)


@router.get(COVER_ROUTE, name=f"{MENU_KEY}_procurar_capa")
def found_cover(request: Request, token: str = "") -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        refusal = _refusal(access)
        if refusal is not None:
            return refusal
        entity_id = access.entity_id
    try:
        owner, url = _signer.loads(token, max_age=TOKEN_SECONDS)
    except BadData:
        owner, url = 0, ""
    if owner != entity_id:
        return _answer({"error": "Procure outra vez."}, 404)
    try:
        content, _ = fetch(url, max_bytes=MAX_MB * 1024 * 1024, deadline=time.monotonic() + COVER_SECONDS)
        cover = cover_bytes(content)
    except (FetchError, CatalogError) as error:
        return _answer({"error": str(error)}, 422)
    return Response(
        cover, media_type="image/webp",
        headers={"Cache-Control": f"private, max-age={TOKEN_SECONDS}", "X-Content-Type-Options": "nosniff"},
    )


__all__ = ["COVER_ROUTE", "SEARCH_ROUTE", "cover_token", "load_cover", "router"]
