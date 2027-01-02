"""Faturas enviadas, no separador Faturas de Compras e stock: enviar, acompanhar a leitura, rever e registar.

O ecra e o de stock.py; aqui ficam so os enderecos proprios das faturas. As paginas da fatura saem daqui, com o mesmo
acesso do ecra, e nunca da pasta publica do site.
"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, File, Form, Request, UploadFile, status
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from appgenesis.db.session import SessionLocal
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.canteen import invoices as service
from appgenesis.modules.canteen.invoices import ReviewLine
from appgenesis.modules.canteen.purchases import HeaderInput
from appgenesis.modules.canteen.stock import Actor
from appgenesis.routes.bookstore.access import MenuAccess, menu_actions, open_menu, refuse
from appgenesis.routes.canteen.stock import INVOICES_TAB, MAX_FORM_FIELDS, MENU_KEY, ROUTE, back_to, render_page
from appgenesis.services.access_actions import ACTION_CRIAR, ACTION_ELIMINAR

router = APIRouter()

CATALOG_MENU = "cantina_catalogo"
NOT_ALLOWED = "Não tem permissão para esta ação."
PRIVATE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


def start_reading(background: BackgroundTasks, invoice: object) -> None:
    # Le o SessionLocal deste modulo na altura: os testes trocam-no.
    background.add_task(service.read_invoice, SessionLocal, invoice.id, invoice.attempt)


def can_discard(access: MenuAccess, invoice: object) -> bool:
    """Quem enviou por engano pode descartar o que enviou."""
    return ACTION_ELIMINAR in access.actions or invoice.created_by_user_id == access.user["id"]


# ###################################################################################
# (1) ENVIAR E ACOMPANHAR
# ###################################################################################
@router.post(f"{ROUTE}/faturas", name=f"{MENU_KEY}_enviar_fatura")
def send_invoice(
    request: Request, background: BackgroundTasks, ficheiro: list[UploadFile] = File([])
) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        if ACTION_CRIAR not in access.actions:
            return refuse(request, NOT_ALLOWED)
        contents = [upload.file.read(service.MAX_BYTES + 1) for upload in ficheiro[:service.MAX_FILES + 1]]
        try:
            invoice = service.create_invoice(
                session, access.entity_id, contents, Actor(access.user["id"], access.user["full_name"]))
            session.commit()
        except CatalogError as error:
            session.rollback()
            return render_page(request, session, access, INVOICES_TAB, error=str(error))
        start_reading(background, invoice)
        return back_to(INVOICES_TAB, editar=str(invoice.number))


@router.get(f"{ROUTE}/faturas/{{number}}/estado", name=f"{MENU_KEY}_estado_fatura")
def invoice_state(request: Request, number: int) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        try:
            state, _ = service.current_state(service.get_invoice(session, access.entity_id, number))
        except CatalogError:
            state = "gone"
        return JSONResponse({"state": state}, headers=PRIVATE)


@router.get(f"{ROUTE}/faturas/{{number}}/paginas/{{position}}", name=f"{MENU_KEY}_pagina_fatura")
def invoice_page(request: Request, number: int, position: int) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        try:
            page = service.get_page(session, service.get_invoice(session, access.entity_id, number), position)
        except CatalogError as error:
            return refuse(request, str(error), status.HTTP_404_NOT_FOUND)
        extension = "pdf" if page.media_type == service.PDF else "jpg"
        return Response(page.content, media_type=page.media_type, headers={
            **PRIVATE, "Content-Disposition": f'inline; filename="fatura-{number}-{position}.{extension}"'})


# ###################################################################################
# (2) LER OUTRA VEZ, DESCARTAR E REGISTAR
# ###################################################################################
def _register(
    request: Request, session: Session, access: MenuAccess, number: int, header: HeaderInput, total: str,
    lines: list[ReviewLine],
) -> Response:
    try:
        purchase = service.register_invoice(
            session, access.entity_id, number, header, total, lines,
            Actor(access.user["id"], access.user["full_name"]),
            ACTION_CRIAR in menu_actions(session, access, CATALOG_MENU),
        )
        session.commit()
    except CatalogError as error:
        session.rollback()
        typed = {
            "supplier": header.supplier, "date": header.purchased_on, "invoice": header.invoice_number,
            "total": total, "notes": header.notes, "lines": [service.line_values(line) for line in lines],
        }
        return render_page(request, session, access, INVOICES_TAB, editing=number, typed=typed, error=str(error))
    return back_to(INVOICES_TAB, success=f"Compra {purchase.number} registada. Os artigos já estão no stock.")


@router.post(
    f"{ROUTE}/faturas/{{number}}", name=f"{MENU_KEY}_gravar_fatura", form_limits={"max_fields": MAX_FORM_FIELDS})
def save_invoice(
    request: Request,
    background: BackgroundTasks,
    number: int,
    operacao: str = Form(""),
    fornecedor: str = Form(""),
    data: str = Form(""),
    fatura: str = Form(""),
    notas: str = Form(""),
    total: str = Form(""),
    destino: list[str] = Form([]),
    quantidade: list[str] = Form([]),
    unidades: list[str] = Form([]),
    valor: list[str] = Form([]),
    texto: list[str] = Form([]),
    peso: list[str] = Form([]),
    nome: list[str] = Form([]),
    codigo: list[str] = Form([]),
    preco: list[str] = Form([]),
    vende: list[str] = Form([]),
) -> Response:
    with SessionLocal() as session:
        access = open_menu(request, session, MENU_KEY)
        if isinstance(access, Response):
            return access
        try:
            invoice = service.get_invoice(session, access.entity_id, number)
            if operacao == "descartar":
                if not can_discard(access, invoice):
                    return refuse(request, NOT_ALLOWED)
                service.discard_invoice(session, access.entity_id, number)
                session.commit()
                return back_to(INVOICES_TAB, success="Fatura descartada.")
            if ACTION_CRIAR not in access.actions:
                return refuse(request, NOT_ALLOWED)
            if operacao == "reler":
                invoice = service.restart_reading(session, access.entity_id, number)
                session.commit()
                start_reading(background, invoice)
                return back_to(INVOICES_TAB, editar=str(number))
        except CatalogError as error:
            session.rollback()
            return back_to(INVOICES_TAB, error=str(error))
        columns = (destino, quantidade, unidades, valor, texto, peso, nome, codigo, preco, vende)
        if operacao != "registar" or len({len(column) for column in columns}) > 1:
            return refuse(request, "O formulário chegou incompleto. Volte a abrir o ecrã.", status.HTTP_400_BAD_REQUEST)
        # Uma linha que a pessoa juntou e nao chegou a usar nao conta.
        lines = [
            ReviewLine(
                choice=row[0].strip(), packages=row[1], units=row[2], paid=row[3], text=" ".join(row[4].split())[:200],
                weighed=row[5] == "sim", name=row[6], barcode=row[7], price=row[8], is_final=row[9] != "nao")
            for row in zip(*columns) if any(row[index].strip() for index in (0, 3, 4))
        ]
        header = HeaderInput(fornecedor, data, fatura, notas)
        return _register(request, session, access, number, header, total, lines)


__all__ = ["router"]
