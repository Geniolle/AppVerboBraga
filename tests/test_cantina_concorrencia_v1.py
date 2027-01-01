"""Cantina em Postgres: duas pessoas a vender ao mesmo tempo. docs/specs/cantina-pos-v1.md

So corre com CANTINA_TEST_DATABASE_URL (job browser do CI): o SQLite nao tem bloqueios por linha.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from appgenesis.models import CanteenSale
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.modules.canteen.payment_methods import ensure_methods, list_methods
from appgenesis.modules.canteen.sales import PaymentInput, SaleLineInput, register_sale

from test_cantina_base_v1 import IGREJA, VENDEDOR, client, factory  # noqa: F401 - fixtures
from test_cantina_pos_v1 import CAKE, CASH, MENU, _settings, _stock, seller  # noqa: F401 - fixtures

pytestmark = pytest.mark.skipif(
    not os.environ.get("CANTINA_TEST_DATABASE_URL"), reason="Precisa de Postgres: CANTINA_TEST_DATABASE_URL.")


def _together(factory, sales):  # noqa: F811
    """Cada venda: (artigo, preco, pedido). Devolve quantas ficaram registadas."""
    with factory() as session:
        ensure_methods(session, IGREJA)
        method = next(row.id for row in list_methods(session, IGREJA) if row.name == CASH)
        session.commit()

    def sell(sale):
        product, price, request_id = sale
        amount = Decimal(price)
        with factory() as session:
            try:
                number = register_sale(
                    session, IGREJA, request_id, [SaleLineInput(product, 1, amount)],
                    [PaymentInput(method, amount, amount)], Actor(VENDEDOR, "Teste")).number
                session.commit()
                return number
            except CatalogError:
                session.rollback()
                return None

    with ThreadPoolExecutor(len(sales)) as pool:
        return [number for number in pool.map(sell, sales) if number is not None]


def test_menu_e_avulso_ao_mesmo_tempo_nunca_passam_do_stock(seller, factory):  # noqa: F811
    _settings(factory, allow_sale_without_stock=False)
    # Cinco bolos. Cada menu leva dois, cada avulso leva um.
    sales = [(MENU, "2.00", str(uuid4())) for _ in range(4)] + [(CAKE, "1.00", str(uuid4())) for _ in range(4)]
    numbers = _together(factory, sales)
    stock = _stock(factory)  # confirma tambem que o stock e a soma dos movimentos
    # Pode sobrar um, se so restarem menus.
    assert stock["Bolo"] in {0, 1}
    assert len(set(numbers)) == len(numbers) >= 3


def test_o_mesmo_pedido_ao_mesmo_tempo_vende_uma_vez(seller, factory):  # noqa: F811
    request_id = str(uuid4())
    numbers = _together(factory, [(MENU, "2.00", request_id)] * 6)
    assert len(numbers) == 6 and len(set(numbers)) == 1
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(CanteenSale)) == 1
    assert _stock(factory)["Bolo"] == 3
