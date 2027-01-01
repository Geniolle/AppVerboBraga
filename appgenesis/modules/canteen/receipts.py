"""Comprovativo da venda por email. docs/specs/cantina-pos-v1.md

O desenho, a escolha do endereco e o envio sao os da Livraria (bookstore/receipts.py).
"""

from __future__ import annotations

from email.message import EmailMessage

from sqlalchemy.orm import Session

from appgenesis.modules.bookstore.receipts import ShopTexts, write_receipt
from appgenesis.modules.canteen.sales import SaleDetail
from appgenesis.modules.canteen.settings import read_settings, store_identity


def build_receipt(session: Session, detail: SaleDetail, recipient: str, base_url: str) -> EmailMessage:
    entity_id, gift = detail.sale.entity_id, detail.sale.gift_reason
    texts = read_settings(session, entity_id)
    shop = ShopTexts(*store_identity(session, entity_id), texts.receipt_header, texts.receipt_footer)
    if gift:
        return write_receipt(detail, recipient, base_url, shop, [f"Oferta: {gift}"], "oferta", "Oferta")
    return write_receipt(detail, recipient, base_url, shop)


__all__ = ["build_receipt"]
