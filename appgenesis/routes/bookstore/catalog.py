"""Ecra Catalogo: livros, categorias, autores, editoras e fornecedores, cada um no seu separador.

Um so endereco para ver (GET) e gravar (POST). Com um erro, a pagina volta com o que a pessoa escreveu.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, File, Form, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.models import BookstoreProduct
from appgenesis.modules.bookstore import catalog as service
from appgenesis.modules.bookstore.book_scan import is_enabled as scan_is_enabled
from appgenesis.modules.bookstore.catalog import NEW_PREFIX, CatalogError, ProductInput
from appgenesis.modules.bookstore.covers import MAX_MB, delete_cover, store_cover
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.routes.bookstore.access import MenuAccess, menu_actions, open_menu, refuse
from appgenesis.routes.bookstore.values import money, record_key
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_EDITAR, ACTION_ELIMINAR
from appgenesis.services.app_shell_context import get_app_shell_context_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.web.templates import templates

router = APIRouter()

MENU_KEY = "livraria_catalogo"
ROUTE = MODULE_MENUS[MENU_KEY].route
BOOKS_TAB = "livros"
# separador: (tipo em bookstore_lists, plural, singular, se e feminino)
TABS: dict[str, tuple[str, str, str, bool]] = {
    BOOKS_TAB: ("", "Livros", "livro", False),
    "categorias": ("category", "Categorias", "categoria", True),
    "autores": ("author", "Autores", "autor", False),
    "editoras": ("publisher", "Editoras", "editora", True),
    "fornecedores": ("supplier", "Fornecedores", "fornecedor", False),
}
ACTIVE, INACTIVE = "ativo", "inativo"
IMPORT_ROUTE = f"{ROUTE}/importar"
SEARCH_ROUTE = f"{ROUTE}/procurar"
SCAN_ROUTE = f"{ROUTE}/scanner"
FROM_SCANNER = "scanner"
PURCHASES_MENU_KEY = "livraria_compras"
TAB_LINKS = [(key, label) for key, (_, label, _, _) in TABS.items()]


def can_import(session: Session, access: MenuAccess) -> bool:
    """A importacao cria livros e compras: precisa de Criar nos dois menus."""
    return ACTION_CRIAR in access.actions and ACTION_CRIAR in menu_actions(session, access, PURCHASES_MENU_KEY)


# ###################################################################################
# (1) VALORES PARA O ECRA
# ###################################################################################
def _availability(row: BookstoreProduct) -> tuple[str, str]:
    if row.stock_quantity <= 0:
        return "out", "Esgotado"
    if row.stock_quantity <= row.min_stock:
        return "low", "Repor"
    return "ok", "Disponível"


def _product_row(row: BookstoreProduct, names: dict[int, str]) -> dict[str, Any]:
    availability, availability_label = _availability(row)
    return {
        "key": row.number,
        "label": row.title,
        "author": names.get(row.author_id, "-"),
        "cover": row.cover_path or "",
        "price": money(row.price),
        "average_cost": money(row.average_cost),
        "stock": row.stock_quantity,
        "availability": availability,
        "availability_label": availability_label,
        "is_active": row.is_active,
    }


def _product_form(row: BookstoreProduct) -> dict[str, str]:
    return {
        "titulo": row.title,
        "categoria": str(row.category_id or ""),
        "autor": str(row.author_id or ""),
        "editora": str(row.publisher_id or ""),
        "isbn": row.isbn or "",
        "codigo_barras": row.barcode or "",
        "preco": f"{row.price:.2f}".replace(".", ","),
        "stock_minimo": str(row.min_stock),
        "estado": ACTIVE if row.is_active else INACTIVE,
    }


# ###################################################################################
# (2) PAGINA
# ###################################################################################
def _page(
    request: Request,
    session: Session,
    access: MenuAccess,
    tab: str,
    editing: int | None,
    *,
    typed: dict[str, str] | None = None,
    error: str = "",
) -> Response:
    kind, plural, singular, feminine = TABS[tab]
    context: dict[str, Any] = {
        **get_app_shell_context_v1(
            session,
            user_id=access.user["id"],
            entity_id=access.entity_id,
            menu_key=MENU_KEY,
            visible_menu_keys=access.visible_menu_keys,
        ),
        "route": ROUTE,
        "tabs": TAB_LINKS,
        "import_route": IMPORT_ROUTE if can_import(session, access) else "",
        "tab": tab,
        "plural": plural,
        "singular": singular,
        "feminine": feminine,
        "books": tab == BOOKS_TAB,
        "suppliers": tab == "fornecedores",
        "suppliers_route": f"{ROUTE}?tab=fornecedores",
        "search_route": SEARCH_ROUTE,
        "scan_route": SCAN_ROUTE if tab == BOOKS_TAB and ACTION_CRIAR in access.actions and scan_is_enabled() else "",
        "new_prefix": NEW_PREFIX,
        "can_create": ACTION_CRIAR in access.actions,
        "can_edit": ACTION_EDITAR in access.actions,
        "can_delete": ACTION_ELIMINAR in access.actions,
        "pos_route": MODULE_MENUS["livraria_pos"].route if "livraria_pos" in access.visible_menu_keys else "",
        "cover_max_mb": MAX_MB,
        "error": error,
    }
    current = None
    if tab == BOOKS_TAB:
        items = service.list_items(session, access.entity_id)
        names = {item.id: item.name for item in items}
        products = service.list_products(session, access.entity_id)
        rows = [_product_row(row, names) for row in products]
        product = next((row for row in products if row.number == editing), None)
        current = _product_form(product) if product else None
        context["cover"] = product.cover_path or "" if product else ""
        locked = [key for key in ("isbn", "codigo_barras") if current[key]] if product and service.has_movements(
            session, product) else []
        context["locked_fields"] = locked
        if typed and current:
            typed = {**typed, **{key: current[key] for key in locked}}  # bloqueado: mostra sempre o que esta gravado
        context["sites"] = [
            item for item in items if item.kind == "supplier" and item.is_active and item.website
        ]
        context["choices"] = [
            {
                "field": field,
                "label": label,
                # Um valor inativo so aparece no livro que ja o tem.
                "items": [
                    item for item in items
                    if item.kind == item_kind and (item.is_active or (current or {}).get(field) == str(item.id))
                ],
            }
            for field, label, item_kind in (
                ("categoria", "Categoria", "category"),
                ("autor", "Autor", "author"),
                ("editora", "Editora", "publisher"),
            )
        ]
    else:
        items = service.list_items(session, access.entity_id, kind)
        rows = [{"key": item.id, "label": item.name, "website": item.website, "is_active": item.is_active} for item in items]
        item = next((item for item in items if item.id == editing), None)
        if item:
            current = {"nome": item.name, "site": item.website or "", "estado": ACTIVE if item.is_active else INACTIVE}
    if error and editing is not None and current is None:
        return _back(tab, error=error)  # alguem eliminou o registo entretanto: ja nao ha formulario
    context |= {
        "active_rows": [row for row in rows if row["is_active"]],
        "inactive_rows": [row for row in rows if not row["is_active"]],
        "editing": editing if current else None,
        "edit_values": (typed or current) if current else {},
        "create_values": typed if typed and editing is None else {},
    }
    return templates.TemplateResponse(
        request,
        "modules/bookstore/catalog.html",
        context,
        status_code=422 if error else 200,
        headers={"Cache-Control": "no-store"},
    )


def _back(tab: str, **message: str) -> Response:
    return RedirectResponse(url=f"{ROUTE}?{urlencode({'tab': tab, **message})}", status_code=status.HTTP_303_SEE_OTHER)


@router.get(ROUTE, response_class=HTMLResponse, name=MENU_KEY)
@cached_request
def catalog_page(request: Request, tab: str = BOOKS_TAB, editar: str = "") -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        return _page(request, session, access, tab if tab in TABS else BOOKS_TAB, record_key(editar))


# ###################################################################################
# (3) GRAVAR E ELIMINAR
# ###################################################################################
def _save(
    session: Session, entity_id: int, tab: str, key: int | None, typed: dict[str, str], cover: UploadFile | None,
    remove_cover: bool,
) -> None:
    """Grava e faz commit. Um ficheiro so fica no disco se a base de dados ficar com ele."""
    is_active = typed["estado"] != INACTIVE
    if tab != BOOKS_TAB:
        service.save_item(session, entity_id, TABS[tab][0], typed["nome"], is_active, key, typed["site"])
        session.commit()
        return
    product = service.save_product(
        session,
        entity_id,
        ProductInput(
            title=typed["titulo"], category_id=typed["categoria"],
            author_id=service.item_id_for(session, entity_id, "author", typed["autor"]),
            publisher_id=service.item_id_for(session, entity_id, "publisher", typed["editora"]), isbn=typed["isbn"], barcode=typed["codigo_barras"],
            price=typed["preco"], min_stock=typed["stock_minimo"], is_active=is_active,
        ),
        key,
    )
    old_cover, new_cover = product.cover_path, ""
    if cover is not None and cover.filename:
        new_cover = store_cover(cover.file)
        product.cover_path = new_cover
    elif remove_cover:
        product.cover_path = None
    try:
        session.commit()
    except Exception:
        delete_cover(new_cover)
        raise
    if old_cover != product.cover_path:
        delete_cover(old_cover)


def _delete(session: Session, entity_id: int, tab: str, key: int | None) -> None:
    if key is None:
        raise CatalogError("Este registo já não existe.")
    if tab == BOOKS_TAB:
        cover = service.delete_product(session, entity_id, key)
        session.commit()
        delete_cover(cover)
    else:
        service.delete_item(session, entity_id, TABS[tab][0], key)
        session.commit()


@router.post(ROUTE, response_class=HTMLResponse, name=f"{MENU_KEY}_gravar")
def catalog_save(
    request: Request,
    tab: str = BOOKS_TAB,
    editar: str = "",
    operacao: str = Form("guardar"),
    titulo: str = Form(""),
    categoria: str = Form(""),
    autor: str = Form(""),
    editora: str = Form(""),
    isbn: str = Form(""),
    codigo_barras: str = Form(""),
    preco: str = Form(""),
    stock_minimo: str = Form(""),
    nome: str = Form(""),
    site: str = Form(""),
    estado: str = Form(ACTIVE),
    capa: UploadFile | None = File(None),
    retirar_capa: str = Form(""),
    origem: str = Form(""),
) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        key = record_key(editar)
        deleting = operacao == "eliminar"
        needed = ACTION_ELIMINAR if deleting else ACTION_EDITAR if editar else ACTION_CRIAR
        if needed not in access.actions:
            return refuse(request, "Não tem permissão para esta ação.")
        if tab not in TABS or (editar and key is None):
            return refuse(request, "Este registo já não existe.", status.HTTP_404_NOT_FOUND)
        singular, feminine = TABS[tab][2].capitalize(), TABS[tab][3]
        if deleting:
            try:
                _delete(session, access.entity_id, tab, key)
            except CatalogError as error:
                session.rollback()
                return _back(tab, error=str(error))
            return _back(tab, success=f"{singular} eliminad{'a' if feminine else 'o'}.")
        typed = {
            "titulo": titulo, "categoria": categoria, "autor": autor, "editora": editora, "isbn": isbn,
            "codigo_barras": codigo_barras, "preco": preco, "stock_minimo": stock_minimo, "nome": nome, "site": site,
            "estado": estado, "origem": origem,
        }
        if ACTION_CRIAR not in access.actions and NEW_PREFIX in (autor[:len(NEW_PREFIX)], editora[:len(NEW_PREFIX)]):
            return refuse(request, "Não tem permissão para esta ação.")
        try:
            _save(session, access.entity_id, tab, key, typed, capa, bool(retirar_capa))
        except CatalogError as error:
            session.rollback()
            return _page(request, session, access, tab, key, typed=typed, error=str(error))
        # Veio do Scanner: a pagina volta com ele aberto, pronto para o livro seguinte.
        again = {"scanner": "1"} if origem == FROM_SCANNER and tab == BOOKS_TAB else {}
        return _back(tab, success=f"{singular} guardad{'a' if feminine else 'o'}.", **again)


__all__ = ["IMPORT_ROUTE", "MENU_KEY", "ROUTE", "SCAN_ROUTE", "SEARCH_ROUTE", "TAB_LINKS", "can_import", "router"]
