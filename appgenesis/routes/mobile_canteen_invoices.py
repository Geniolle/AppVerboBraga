"""Faturas da Cantina no app: enviar, acompanhar a leitura, rever e registar. docs/specs/cantina-pos-v1.md

As regras e o acesso sao os do site (menu cantina_compras): aqui so muda o formato. Erros no formato do app.
"""

from __future__ import annotations

import base64
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.canteen import invoices as service
from appgenesis.modules.canteen.catalog import list_products
from appgenesis.modules.canteen.invoices import ReviewLine
from appgenesis.modules.canteen.purchases import HeaderInput, same_invoice, today
from appgenesis.modules.canteen.stock import Actor
from appgenesis.routes.bookstore.access import MenuAccess, access_for, menu_actions
from appgenesis.routes.canteen.invoices import CATALOG_MENU, NOT_ALLOWED, can_discard, start_reading
from appgenesis.routes.canteen.stock import INVOICE_LABELS, MENU_KEY
from appgenesis.routes.mobile_routes import MOBILE_API_PREFIX, MobileRoute, _authenticated
from appgenesis.services.access_actions import ACTION_CRIAR
from appgenesis.services.system_fields import format_created_at_v1

router = APIRouter(prefix=f"{MOBILE_API_PREFIX}/canteen/faturas", tags=["mobile"], route_class=MobileRoute)

MAX_LINES = 200


# ###################################################################################
# (1) ACESSO E ERROS
# ###################################################################################
def _refused() -> HTTPException:
    return HTTPException(403, detail={"code": "PEDIDO_RECUSADO", "message": NOT_ALLOWED})


@contextmanager
def _open(request: Request, action: str | None = None) -> Iterator[tuple[Session, MenuAccess, Actor]]:
    """Entra com o acesso do site; uma recusa das regras desfaz tudo e chega ao app com a mensagem."""
    with _authenticated(request) as (session, actor):
        user = {"id": actor.user_id, "full_name": actor.full_name, "login_email": actor.login_email,
                "entity_user_id": actor.entity_user_id}
        access = access_for(session, user, actor.entity_id, MENU_KEY)
        if action and action not in access.actions:
            raise _refused()
        try:
            yield session, access, Actor(actor.user_id, actor.full_name)
        except CatalogError as error:
            session.rollback()
            raise HTTPException(409, detail={"code": "FATURA_RECUSADA", "message": str(error)}) from error


# ###################################################################################
# (2) CONSULTA
# ###################################################################################
@router.get("")
def mobile_invoices(request: Request) -> dict[str, Any]:
    with _open(request) as (session, access, _):
        rows = []
        for invoice in service.list_open(session, access.entity_id):
            state, _problem = service.current_state(invoice)
            draft = invoice.draft or {}
            rows.append({
                "number": invoice.number, "state": state, "state_label": INVOICE_LABELS[state],
                "sent": format_created_at_v1(invoice.created_at), "by": invoice.created_by_name,
                "supplier": draft.get("supplier", ""), "invoice": draft.get("invoice", ""),
                "total": draft.get("total", ""),
            })
        return {"can_send": ACTION_CRIAR in access.actions, "max_photos": service.MAX_FILES, "invoices": rows}


def _products(session: Session, entity_id: int) -> list[dict[str, Any]]:
    """O app escolhe pelo nome: dois artigos com o mesmo nome levam o codigo de barras."""
    rows = [row for row in list_products(session, entity_id, packs=False) if row.is_active]
    names = {row.number: f"{row.title} ({row.size})" if row.size else row.title for row in rows}
    repeated = Counter(names.values())
    return [
        {
            "number": row.number, "barcode": row.barcode or "",
            "name": f"{names[row.number]} ({row.barcode or row.number})"
            if repeated[names[row.number]] > 1 else names[row.number],
        }
        for row in rows
    ]


@router.get("/{number}")
def mobile_invoice(request: Request, number: int) -> dict[str, Any]:
    with _open(request) as (session, access, _):
        invoice = service.get_invoice(session, access.entity_id, number)
        state, problem = service.current_state(invoice)
        draft = invoice.draft or {
            "supplier": "", "date": today().isoformat(), "invoice": "", "total": "", "notes": "", "lines": []}
        same = same_invoice(session, access.entity_id, draft["supplier"], draft["invoice"]) if state != "done" else None
        return {
            "number": number, "state": state, "problem": problem, "draft": draft,
            "pages": service.page_numbers(session, invoice),
            "repeated": same.number if same else None,
            "products": _products(session, access.entity_id),
            "can_save": ACTION_CRIAR in access.actions,
            "can_discard": can_discard(access, invoice),
            "can_create_products": ACTION_CRIAR in menu_actions(session, access, CATALOG_MENU),
        }


@router.get("/{number}/estado")
def mobile_invoice_state(request: Request, number: int) -> dict[str, str]:
    with _open(request) as (session, access, _):
        return {"state": service.current_state(service.get_invoice(session, access.entity_id, number))[0]}


@router.get("/{number}/paginas/{position}")
def mobile_invoice_page(request: Request, number: int, position: int) -> dict[str, str]:
    """A fotografia dentro da resposta: o endereco dela pede o token, que uma imagem nao leva. Um PDF ve-se no site."""
    with _open(request) as (session, access, _):
        page = service.get_page(session, service.get_invoice(session, access.entity_id, number), position)
        if page.media_type == service.PDF:
            return {"image": ""}
        return {"image": f"data:{page.media_type};base64,{base64.b64encode(page.content).decode()}"}


# ###################################################################################
# (3) ENVIAR, LER OUTRA VEZ, DESCARTAR E REGISTAR
# ###################################################################################
@router.post("")
def mobile_send_invoice(
    request: Request, background: BackgroundTasks, ficheiro: list[UploadFile] = File(...)
) -> dict[str, int]:
    with _open(request, ACTION_CRIAR) as (session, access, who):
        contents = [upload.file.read(service.MAX_BYTES + 1) for upload in ficheiro[:service.MAX_FILES + 1]]
        invoice = service.create_invoice(session, access.entity_id, contents, who)
        session.commit()
        start_reading(background, invoice)
        return {"number": invoice.number}


@router.post("/{number}/ler")
def mobile_read_again(request: Request, background: BackgroundTasks, number: int) -> dict[str, int]:
    with _open(request, ACTION_CRIAR) as (session, access, _):
        invoice = service.restart_reading(session, access.entity_id, number)
        session.commit()
        start_reading(background, invoice)
        return {"number": number}


@router.post("/{number}/descartar")
def mobile_discard_invoice(request: Request, number: int) -> dict[str, str]:
    with _open(request) as (session, access, _):
        if not can_discard(access, service.get_invoice(session, access.entity_id, number)):
            raise _refused()
        service.discard_invoice(session, access.entity_id, number)
        session.commit()
        return {"message": "Fatura descartada."}


class LineBody(BaseModel):
    choice: str = Field("", max_length=20)
    packages: str = Field("", max_length=20)
    units: str = Field("", max_length=20)
    paid: str = Field("", max_length=20)
    text: str = Field("", max_length=200)
    weighed: bool = False
    name: str = Field("", max_length=300)
    barcode: str = Field("", max_length=40)
    price: str = Field("", max_length=20)
    is_final: bool = True


class RegisterBody(BaseModel):
    supplier: str = Field("", max_length=300)
    date: str = Field("", max_length=20)
    invoice: str = Field("", max_length=200)
    total: str = Field("", max_length=20)
    notes: str = Field("", max_length=2000)
    lines: list[LineBody] = Field(max_length=MAX_LINES)


@router.post("/{number}/registar")
def mobile_register_invoice(request: Request, number: int, body: RegisterBody) -> dict[str, str]:
    with _open(request, ACTION_CRIAR) as (session, access, who):
        purchase = service.register_invoice(
            session, access.entity_id, number, HeaderInput(body.supplier, body.date, body.invoice, body.notes),
            body.total, [ReviewLine(**line.model_dump()) for line in body.lines], who,
            ACTION_CRIAR in menu_actions(session, access, CATALOG_MENU),
        )
        session.commit()
        return {"message": f"Compra {purchase.number} registada. Os artigos já estão no stock."}


__all__ = ["router"]
