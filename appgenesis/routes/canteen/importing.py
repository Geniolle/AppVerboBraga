"""Separador Importar do Catalogo: simula, grava e recebe as imagens da folha AppVerboCafé.

A pagina so tem o formulario. import_v1.js envia o ficheiro e mostra o relatorio que volta em HTML:
o ficheiro fica no browser entre a simulacao e a gravacao, por isso nunca se guarda no servidor.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from fastapi import APIRouter, File, Form, Request, UploadFile, status
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.covers import MAX_MB as COVER_MAX_MB
from appgenesis.modules.bookstore.covers import delete_cover, store_cover
from appgenesis.modules.bookstore.importing import Note
from appgenesis.modules.bookstore.workbook import MAX_MB
from appgenesis.modules.canteen.importing import Report, import_workbook
from appgenesis.modules.canteen.stock import Actor, lock_products
from appgenesis.routes.bookstore.access import MenuAccess, open_menu, refuse
from appgenesis.routes.canteen.catalog import IMPORT_ROUTE, MENU_KEY, ROUTE, TAB_LINKS, can_import
from appgenesis.routes.bookstore.values import money, record_key
from appgenesis.services.app_shell_context import get_app_shell_context_v1
from appgenesis.services.request_cache import cached_request
from appgenesis.web.templates import templates

router = APIRouter()

NO_PERMISSION = "Para importar precisa de Criar no Catálogo e em Compras e stock."
NO_STORE = {"Cache-Control": "no-store"}


# ###################################################################################
# (1) PAGINA
# ###################################################################################
def _open(request: Request, session: Session) -> MenuAccess | Response:
    access = open_menu(request, session, MENU_KEY)
    if isinstance(access, MenuAccess) and not can_import(session, access):
        return refuse(request, NO_PERMISSION)
    return access


@router.get(IMPORT_ROUTE, response_class=HTMLResponse, name="cantina_importar")
@cached_request
def import_page(request: Request) -> Response:
    with SessionLocal() as session:
        access = _open(request, session)
        if isinstance(access, Response):
            return access
        return templates.TemplateResponse(
            request,
            "modules/canteen/import.html",
            {
                **get_app_shell_context_v1(
                    session, user_id=access.user["id"], entity_id=access.entity_id, menu_key=MENU_KEY,
                    visible_menu_keys=access.visible_menu_keys,
                ),
                "route": ROUTE, "import_route": IMPORT_ROUTE, "tabs": TAB_LINKS, "tab": "importar",
                "max_mb": MAX_MB, "cover_max_mb": COVER_MAX_MB,
            },
            headers=NO_STORE,
        )


# ###################################################################################
# (2) SIMULAR E GRAVAR A FOLHA
# ###################################################################################
def _notes(notes: list[Note]) -> list[dict[str, str]]:
    return [
        {"place": f"{note.sheet}, linha {note.row}", "item": note.item or "-", "message": note.message} for note in notes
    ]


def _report_context(report: Report, done: bool) -> dict[str, Any]:
    covers: dict[str, list[int]] = defaultdict(list)
    for item in report.items:
        # Na simulacao os artigos novos ainda nao existem: so depois de gravar recebem a imagem.
        if item.image and not item.product.image_path and (done or not item.is_new):
            covers[item.image].append(item.product.number)
    new_items, new_packs = report.new_items, report.new_packs
    return {
        "done": done,
        "fingerprint": report.fingerprint,
        "nothing_new": not new_items and not new_packs and not report.purchases,
        "stats": [
            (len(new_items), "artigo novo", "artigos novos"),
            (len(report.items) - len(new_items), "artigo já no Catálogo", "artigos já no Catálogo"),
            (len(new_packs), "combo novo", "combos novos"),
            (len(report.packs) - len(new_packs), "combo já no Catálogo", "combos já no Catálogo"),
            (len(report.purchases), "compra nova", "compras novas"),
            (report.known_lines, "linha de compra já importada", "linhas de compra já importadas"),
        ],
        "blocked": _notes(report.blocked),
        "warnings": _notes(report.warnings),
        "items": [
            {
                "title": item.title, "detail": " ".join(text for text in (item.brand, item.size) if text) or "-",
                "code": item.code or "-", "price": "-" if item.price is None else money(item.price),
                "state": "Ativo" if item.product.is_active else "Inativo",
            }
            for item in new_items
        ],
        "packs": [
            {"title": pack.title, "contents": contents, "price": money(pack.price)} for pack, _, contents in new_packs
        ],
        "purchases": [
            {
                "number": purchase.number, "date": purchase.purchased_on.strftime("%d/%m/%Y"),
                "supplier": purchase.supplier_name, "quantity": quantity,
                "total": "Doação" if purchase.is_donation else money(total),
            }
            for purchase, quantity, total in report.purchases
        ],
        "purchases_total": money(sum((total for *_, total in report.purchases), 0)),
        "credits": [
            {
                "row": row.number, "document": row.get("ID_INTERNO") or "-",
                "date": day.strftime("%d/%m/%Y") if day else "-", "total": row.get("VALOR A PAGAR") or "-",
                "treasury": row.get("STATUS DA TESOURARIA") or "-",
            }
            for row, day in report.credits
        ],
        "covers": covers,
        "covers_total": sum(len(numbers) for numbers in covers.values()),
        "cover_max_mb": COVER_MAX_MB,
    }


def _fragment(request: Request, context: dict[str, Any]) -> Response:
    return templates.TemplateResponse(
        request, "modules/canteen/import_report.html", context, status_code=422 if context.get("error") else 200,
        headers=NO_STORE,
    )


@router.post(IMPORT_ROUTE, response_class=HTMLResponse, name="cantina_importar_folha")
def import_sheet(
    request: Request, folha: UploadFile | None = File(None), confirmar: str = Form(""),
) -> Response:
    """Sem confirmar, simula. confirmar leva a marca do relatorio que a pessoa viu."""
    with SessionLocal() as session:
        access = _open(request, session)
        if isinstance(access, Response):
            return access
        if folha is None or not folha.filename:
            return _fragment(request, {"error": "Escolha a folha."})
        content = folha.file.read(MAX_MB * 1024 * 1024 + 1)
        actor = Actor(access.user["id"], access.user["full_name"])
        try:
            report = import_workbook(session, access.entity_id, content, actor)
        except CatalogError as error:
            session.rollback()
            return _fragment(request, {"error": str(error)})
        done = bool(confirmar) and confirmar == report.fingerprint
        # Antes de desfazer: depois disso os artigos da simulacao ja nao existem.
        context = _report_context(report, done)
        if done:
            session.commit()
        else:
            session.rollback()
            context["changed"] = bool(confirmar)
        return _fragment(request, context)


# ###################################################################################
# (3) IMAGENS, UMA POR PEDIDO
# ###################################################################################
@router.post(f"{IMPORT_ROUTE}/capa", name="cantina_importar_capa")
def import_cover(request: Request, artigo: str = Form(""), capa: UploadFile | None = File(None)) -> Response:
    """So preenche a imagem de um artigo que ainda nao a tem."""
    with SessionLocal() as session:
        access = _open(request, session)
        if isinstance(access, Response):
            return JSONResponse({"error": "Sessão terminada ou sem acesso."}, status_code=status.HTTP_403_FORBIDDEN)
        new_cover = ""
        try:
            if capa is None or not capa.filename:
                raise CatalogError("Escolha a imagem.")
            number = record_key(artigo)
            product = lock_products(session, access.entity_id, [number])[number]
            if product.image_path:
                return JSONResponse({"saved": False}, headers=NO_STORE)
            new_cover = product.image_path = store_cover(capa.file, "A imagem")
            session.commit()
        except CatalogError as error:
            session.rollback()
            return JSONResponse({"error": str(error)}, status_code=422, headers=NO_STORE)
        except Exception:
            delete_cover(new_cover)
            raise
        return JSONResponse({"saved": True}, headers=NO_STORE)


__all__ = ["router"]
