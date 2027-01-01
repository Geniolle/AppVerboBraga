"""Comprovativo da venda por email. docs/specs/livraria-pos-v1.md

O endereco da pessoa le-se no servidor e o ecra so recebe a versao escondida. Um endereco escrito a mao
serve para um envio: nao se guarda nem fica nos registos do servidor.
"""

from __future__ import annotations

import logging
import re
import smtplib
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from email.message import EmailMessage
from email.utils import formataddr
from html import escape
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from appgenesis.config.settings import settings as app_settings
from appgenesis.models import BookstoreSale, CanteenSale, EntityMember, EntityUser
from appgenesis.modules.bookstore import settings
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.sales import SaleDetail
from appgenesis.services.support_account import is_support_account_email
from appgenesis.services.system_fields import format_created_at_v1

logger = logging.getLogger(__name__)

MAX_EMAIL = 254
SMTP_TIMEOUT = 12
NOT_AN_INVOICE = "Documento interno. Não serve de fatura."
_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,63}")


# ###################################################################################
# (1) PARA QUEM
# ###################################################################################
def clean_email(text: str | None) -> str:
    """O endereco, ou vazio se nao servir."""
    clean = str(text or "").strip()
    return clean if len(clean) <= MAX_EMAIL and _EMAIL.fullmatch(clean) else ""


def mask_email(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}•••@{domain}"


def customer_email(session: Session, sale: BookstoreSale | CanteenSale) -> str:
    """O email da pessoa desta venda: o dos dados dela ou, sem ele, o da conta."""
    if sale.customer_member_id is None:
        return ""
    rows = session.execute(
        select(EntityMember.email, EntityUser.login_email)
        .outerjoin(EntityUser, (EntityUser.entity_id == EntityMember.entity_id) & (EntityUser.member_id == EntityMember.id))
        .where(EntityMember.entity_id == sale.customer_entity_id, EntityMember.id == sale.customer_member_id,
               EntityMember.deleted_at.is_(None))
        .order_by(EntityUser.id)
    ).all()
    found = (clean_email(email) for column in zip(*rows) for email in column)
    return next((email for email in found if email and not is_support_account_email(email)), "")


def receipt_recipient(session: Session, sale: BookstoreSale | CanteenSale, typed: str) -> str:
    if typed.strip():
        email = clean_email(typed)
        if not email:
            raise CatalogError("Este email não é válido. Confirme e tente outra vez.")
        return email
    email = customer_email(session, sale)
    if not email:
        raise CatalogError("Esta pessoa não tem email. Escreva um para enviar o comprovativo."
                           if sale.customer_member_id is not None else "Escreva o email para enviar o comprovativo.")
    return email


# ###################################################################################
# (2) O QUE LEVA
# ###################################################################################
def _euros(value: Decimal) -> str:
    return f"{value:,.2f} €".replace(",", " ").replace(".", ",").replace("-", "−")


def _points(detail: SaleDetail) -> str:
    sale = detail.sale
    if not sale.points or sale.status == "voided":
        return ""
    amount = f"{sale.points} {'ponto' if sale.points == 1 else 'pontos'}"
    return f"Ganha {amount} quando pagar tudo" if detail.due else f"Ganhou {amount}"


@dataclass(frozen=True)
class ShopTexts:
    """O que o comprovativo diz da loja."""

    store: str
    logo: str
    header: str
    footer: str


def build_receipt(session: Session, detail: SaleDetail, recipient: str, base_url: str) -> EmailMessage:
    entity_id = detail.sale.entity_id
    notes = [text for text in (
        f"O desconto inclui um voucher de {_euros(detail.voucher)}." if detail.voucher else "",
        f"Campanha: {', '.join(detail.campaigns)}" if detail.campaigns else "", _points(detail),
    ) if text]
    shop = ShopTexts(*settings.store_identity(session, entity_id), *settings.receipt_texts(session, entity_id))
    return write_receipt(detail, recipient, base_url, shop, notes)


def write_receipt(
    detail: Any, recipient: str, base_url: str, shop: ShopTexts, notes: Sequence[str] = (),
    kind: str = "venda", discount_label: str = "Desconto",
) -> EmailMessage:
    """O mesmo desenho para a Livraria e a Cantina. base_url: o endereco publico do site, para o logotipo."""
    sale = detail.sale
    store, logo, header, footer = shop.store, shop.logo, shop.header, shop.footer
    voided = sale.status == "voided"
    about = [f"Comprovativo de {kind} n.º {sale.document_number}", format_created_at_v1(sale.sold_at),
             f"Atendido por {sale.seller_name}"]
    if detail.customer_name:
        about.append(f"Cliente: {detail.customer_name}")
    # Cada linha: texto, valor, a negrito.
    books: list[tuple[str, str, bool]] = []
    for line in detail.lines:
        books.append((f"{line.quantity} × {line.title}", _euros(line.unit_price * line.quantity), False))
        if line.discount_amount:
            books.append((discount_label, _euros(-line.discount_amount), False))
    sums: list[tuple[str, str, bool]] = [("Total", _euros(sale.total), True)]
    for row in detail.payments:
        when = f", {format_created_at_v1(row.paid_at)}" if row in detail.later else ""
        sums.append((f"{row.method_name}{when}", _euros(row.amount), False))
        if row.change_amount:
            sums += [("Entregue", _euros(row.tendered_amount), False), ("Troco", _euros(row.change_amount), False)]
    if detail.due:
        sums.append(("Falta pagar", _euros(detail.due), True))

    plain = [store, *([header] if header else []), "", *(["ANULADA"] if voided else []), *about, "",
             *(f"{label}: {value}" for label, value, _ in books), "",
             *(f"{label}: {value}" for label, value, _ in sums), "", *notes, NOT_AN_INVOICE,
             *([footer] if footer else [])]

    def block(text: str, style: str = "") -> str:
        return f'<p style="margin:4px 0;{style}">{escape(text).replace(chr(10), "<br>")}</p>'

    def table(rows: list[tuple[str, str, bool]]) -> str:
        return ('<table role="presentation" width="100%" style="border-collapse:collapse;border-top:1px solid #d8dee6;margin:14px 0 0">'
                + "".join(
                    f'<tr style="font-weight:{700 if bold else 400}"><td style="padding:6px 0">{escape(label)}</td>'
                    f'<td style="padding:6px 0 6px 12px;text-align:right;white-space:nowrap">{escape(value)}</td></tr>'
                    for label, value, bold in rows) + "</table>")

    image = logo if logo.startswith("https://") else f"{base_url}{logo}" if logo.startswith("/") else ""
    html = (
        '<div style="max-width:480px;margin:0 auto;padding:16px;color:#13233a;font:16px/1.45 Arial,sans-serif">'
        '<div style="text-align:center">'
        + (f'<img src="{escape(image)}" alt="" style="max-width:160px;max-height:80px">' if image else "")
        + f'<h1 style="margin:8px 0;font-size:20px">{escape(store)}</h1>' + (block(header) if header else "")
        + (block("ANULADA", "font-size:20px;font-weight:700;") if voided else "") + "</div>"
        + f'<div style="margin-top:14px">{"".join(block(text) for text in about)}</div>'
        + table(books) + table(sums) + "".join(block(text) for text in notes)
        + f'<div style="margin-top:18px;color:#56657a;font-size:14px">{block(NOT_AN_INVOICE)}'
        + (block(footer) if footer else "") + "</div></div>"
    )
    message = EmailMessage()
    message["Subject"] = f"{store}: comprovativo de {kind} {sale.document_number}"
    message["From"] = formataddr((store, app_settings.SMTP_FROM_EMAIL))
    message["To"] = recipient
    message.set_content("\n".join(plain))
    message.add_alternative(html, subtype="html")
    return message


# ###################################################################################
# (3) ENVIAR: SEMPRE DEPOIS DE FECHAR A LIGACAO A BASE DE DADOS
# ###################################################################################
def send_receipt(message: EmailMessage) -> bool:
    if not app_settings.SMTP_HOST or not app_settings.SMTP_FROM_EMAIL:
        logger.warning("Comprovativo de venda: email por configurar.")
        return False
    try:
        with smtplib.SMTP(app_settings.SMTP_HOST, app_settings.SMTP_PORT, timeout=SMTP_TIMEOUT) as client:
            if app_settings.SMTP_USE_TLS:
                client.starttls()
            if app_settings.SMTP_USERNAME:
                client.login(app_settings.SMTP_USERNAME, app_settings.SMTP_PASSWORD)
            client.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        # So o tipo: o texto do erro pode trazer o endereco da pessoa.
        logger.warning("Comprovativo de venda: envio falhou (%s).", type(error).__name__)
        return False
    return True


__all__ = [
    "MAX_EMAIL", "ShopTexts", "build_receipt", "clean_email", "customer_email", "mask_email", "receipt_recipient",
    "send_receipt", "write_receipt",
]
