"""Catálogo da Livraria no app: consulta e Scanner, com as mesmas regras de acesso do site (menu livraria_catalogo).

O Scanner lê as fotografias e devolve os valores; só `/livros` grava, pelo mesmo caminho do formulário do site.
Sem internet não há pesquisa. Erros no formato do app (`MobileRoute`).
"""

from __future__ import annotations

import base64
import binascii
from io import BytesIO
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models.bookstore import BOOK_LIST_KINDS
from appgenesis.modules.bookstore import book_scan, catalog, store_search
from appgenesis.modules.bookstore.catalog import NEW_PREFIX, CatalogError, normalize_isbn
from appgenesis.modules.bookstore.web_fetch import FetchError
from appgenesis.modules.bookstore.covers import MAX_MB
from appgenesis.routes.bookstore import book_search
from appgenesis.routes.bookstore.access import MenuAccess, access_for
from appgenesis.routes.bookstore.book_scan import _values
from appgenesis.routes.bookstore.catalog import ACTIVE, BOOKS_TAB, MENU_KEY, _save
from appgenesis.routes.bookstore.pos import _cents
from appgenesis.routes.mobile_routes import MOBILE_API_PREFIX, MobileRoute, _authenticated
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EXIBIR

router = APIRouter(prefix=f"{MOBILE_API_PREFIX}/bookstore/catalogo", tags=["mobile"], route_class=MobileRoute)

NO_VIEW = "Não tem permissão para ver o catálogo."
NO_CREATE = "Não tem permissão para criar livros."


# ###################################################################################
# (1) ACESSO
# ###################################################################################
def _access(session: Session, actor: Any, action: str, message: str) -> MenuAccess:
    user = {"id": actor.user_id, "full_name": actor.full_name, "login_email": actor.login_email,
            "entity_user_id": actor.entity_user_id}
    access = access_for(session, user, actor.entity_id, MENU_KEY)
    if action not in access.actions:
        raise HTTPException(403, detail={"code": "PEDIDO_RECUSADO", "message": message})
    return access


def _availability(stock: int, minimum: int) -> tuple[str, str]:
    if stock <= 0:
        return "out", "Esgotado"
    if stock <= minimum:
        return "low", "Repor"
    return "ok", "Disponível"


# ###################################################################################
# (2) CONSULTA
# ###################################################################################
@router.get("")
def mobile_catalog(request: Request) -> dict[str, Any]:
    with _authenticated(request) as (session, actor):
        access = _access(session, actor, ACTION_EXIBIR, NO_VIEW)
        lists = {kind: catalog.list_items(session, actor.entity_id, kind) for kind in BOOK_LIST_KINDS}
        names = {kind: {row.id: row.name for row in rows} for kind, rows in lists.items()}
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
        can_scan = ACTION_CRIAR in access.actions and book_scan.is_enabled()
        # So os fornecedores com site servem para procurar o livro no Scanner.
        suppliers = [
            {"id": row.id, "name": row.name}
            for row in catalog.list_items(session, actor.entity_id, "supplier") if row.is_active and row.website
        ]
        return {
            "books": books,
            # None: sem Criar ou sem o servico ligado, o app nao mostra o Scanner.
            "scanner": {
                "categories": [{"id": row.id, "name": row.name} for row in lists["category"] if row.is_active],
                "suppliers": suppliers,
            } if can_scan else None,
        }


# ###################################################################################
# (3) SCANNER: LER AS FOTOGRAFIAS
# ###################################################################################
def _name(session: Session, entity_id: int, kind: str, choice: dict[str, Any] | None) -> dict[str, str]:
    """O app trabalha com nomes: o do registo que ja existe ou o lido, com o mais parecido como sugestao."""
    if choice is None:
        return {"name": "", "similar": ""}
    if "label" not in choice:
        return {"name": catalog.get_item(session, entity_id, kind, int(choice["value"])).name, "similar": ""}
    return {"name": choice["label"], "similar": (choice["similar"] or {}).get("label", "")}


@router.post("/scanner")
def mobile_scan(
    request: Request, capa: UploadFile = File(...), contracapa: UploadFile | None = File(None),
) -> dict[str, Any]:
    # A ligacao a base de dados fecha antes do pedido ao servico, que pode demorar.
    with _authenticated(request) as (session, actor):
        entity_id = _access(session, actor, ACTION_CRIAR, NO_CREATE).entity_id
    limit = MAX_MB * 1024 * 1024 + 1
    front = capa.file.read(limit)
    back = contracapa.file.read(limit) if contracapa else b""
    try:
        book = book_scan.scan(front, back or None)
    except (book_scan.ScanError, CatalogError) as error:
        raise HTTPException(422, detail={"code": "LEITURA_RECUSADA", "message": str(error)}) from error
    with SessionLocal() as session:
        values = _values(session, entity_id, book)
        if values["existing"]:
            return {"existing": values["existing"]["label"]}
        return {
            "existing": "",
            "same_title": (values["sameTitle"] or {}).get("label", ""),
            "title": values["titulo"], "isbn": values["isbn"], "barcode": values["codigo_barras"],
            "author": _name(session, entity_id, "author", values["autor"]),
            "publisher": _name(session, entity_id, "publisher", values["editora"]),
            "cover": values["capa"], "notes": values["notes"],
        }


# ###################################################################################
# (4) SCANNER: PROCURAR O LIVRO NO SITE DO FORNECEDOR
# ###################################################################################
class SiteSearchBody(BaseModel):
    supplier: int
    title: str = Field("", max_length=300)
    isbn: str = Field("", max_length=40)


class CoverBody(BaseModel):
    token: str = Field("", max_length=2000)


def order_by_isbn(results: list[store_search.Found], isbn: str) -> list[store_search.Found]:
    """O livro com o mesmo ISBN vai primeiro; os outros mantem a ordem do site."""
    wanted = normalize_isbn(isbn)
    if not wanted:
        return results
    return sorted(results, key=lambda item: wanted not in {normalize_isbn(code) for code in item.isbns})


def _search_error(message: str, status: int = 422) -> HTTPException:
    return HTTPException(status, detail={"code": "PESQUISA_RECUSADA", "message": message})


@router.post("/procurar")
def mobile_site_search(request: Request, body: SiteSearchBody) -> dict[str, Any]:
    # A ligacao a base de dados fecha antes de ir ao site, que pode demorar.
    with _authenticated(request) as (session, actor):
        entity_id = _access(session, actor, ACTION_CRIAR, NO_CREATE).entity_id
        try:
            supplier = catalog.get_item(session, entity_id, "supplier", body.supplier)
        except CatalogError as error:
            raise _search_error(str(error), 404) from error
        website = supplier.website if supplier.is_active else ""
    if not website:
        raise _search_error("Este fornecedor não tem site.")
    try:
        found, incomplete = store_search.search(website, body.title.strip())
    except store_search.SearchError as error:
        raise _search_error(str(error)) from error
    return {
        "incomplete": incomplete,
        "results": [
            {
                "title": item.title, "isbns": list(item.isbns),
                "cover": book_search.cover_token(entity_id, item.image) if item.image else "",
            }
            for item in order_by_isbn(found, body.isbn)
        ],
    }


@router.post("/capa-encontrada")
def mobile_site_cover(request: Request, body: CoverBody) -> dict[str, str]:
    with _authenticated(request) as (session, actor):
        entity_id = _access(session, actor, ACTION_CRIAR, NO_CREATE).entity_id
    try:
        content = book_search.load_cover(entity_id, body.token)
    except (FetchError, CatalogError) as error:
        raise _search_error(str(error)) from error
    return {"cover": f"data:image/webp;base64,{base64.b64encode(content).decode('ascii')}"}


# ###################################################################################
# (5) SCANNER: GUARDAR O LIVRO CONFIRMADO
# ###################################################################################
class BookBody(BaseModel):
    title: str = Field(max_length=300)
    author: str = Field("", max_length=200)
    publisher: str = Field("", max_length=200)
    category: int | None = None
    isbn: str = Field("", max_length=40)
    barcode: str = Field("", max_length=80)
    price: str = Field(max_length=20)
    cover: str = Field("", max_length=4_000_000)


def _cover_file(data_url: str) -> UploadFile | None:
    if not data_url:
        return None
    try:
        content = base64.b64decode(data_url.partition(",")[2], validate=True)
    except binascii.Error as error:
        raise CatalogError("A capa não chegou bem. Leia o livro outra vez.") from error
    return UploadFile(BytesIO(content), filename="capa.webp")


@router.post("/livros")
def mobile_create_book(request: Request, body: BookBody) -> dict[str, str]:
    def name(value: str) -> str:
        # O nome de um registo ativo usa esse registo; outro nome cria-o com o livro.
        return f"{NEW_PREFIX}{value.strip()}" if value.strip() else ""

    with _authenticated(request) as (session, actor):
        access = _access(session, actor, ACTION_CRIAR, NO_CREATE)
        typed = {
            "titulo": body.title, "categoria": str(body.category or ""), "autor": name(body.author),
            "editora": name(body.publisher), "isbn": body.isbn, "codigo_barras": body.barcode,
            "preco": body.price, "stock_minimo": "", "estado": ACTIVE,
        }
        try:
            _save(session, access.entity_id, BOOKS_TAB, None, typed, _cover_file(body.cover), False)
        except CatalogError as error:
            session.rollback()
            raise HTTPException(409, detail={"code": "LIVRO_RECUSADO", "message": str(error)}) from error
        return {"message": f"{' '.join(body.title.split())} guardado no catálogo."}


__all__ = ["router"]
