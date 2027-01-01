"""Cantina: vender artigos e menus, oferecer, anular, pagar compras da gaveta e fechar. docs/specs/cantina-pos-v1.md"""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from appgenesis.models import CanteenProduct, CanteenSale, CanteenSaleLine, CanteenSettings, CanteenStockMovement
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.modules.canteen import cash as cash_service
from appgenesis.modules.canteen.catalog import barcode_locked, PackItemInput, ProductInput, save_product
from appgenesis.modules.canteen.purchases import HeaderInput, LineInput, register_purchase, today
from appgenesis.modules.canteen.stock import stock_differences

from test_cantina_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, VENDEDOR, client, enter, factory,
)

URL = "/cantina/pos"
ORIGIN = {"Origin": "http://testserver"}
CASH, CARD = "Dinheiro", "TPA"
COFFEE, CAKE, WATER, MENU = 1, 2, 3, 4


@pytest.fixture()
def seller(client, factory):
    """Cafe (10, custo 0,10), bolo doado (5, custo 0), agua sem compras e o menu de 2 bolos com 1 cafe."""
    actor = Actor(ADMIN, "Teste")
    with factory() as session:
        for title, price in (("Café", "0,50"), ("Bolo", "1,00"), ("Água", "0,80")):
            save_product(session, IGREJA, ProductInput(title=title, price=price, barcode=f"C-{title}"))
        save_product(session, IGREJA, ProductInput(title="Bolos e café", price="2,00", items=(
            PackItemInput(CAKE, "2"), PackItemInput(COFFEE, "1"))), is_pack=True)
        day = today().isoformat()
        register_purchase(session, IGREJA, HeaderInput("Loja", day), [LineInput(COFFEE, "1", "10", "1,00")], actor)
        register_purchase(
            session, IGREJA, HeaderInput("Membro", day, is_donation=True), [LineInput(CAKE, "5")], actor)
        session.commit()
    enter(client, VENDEDOR)
    _done(_call(client, "abrir", {"amount": 1000}))
    return client


def _state(client):
    return client.get(f"{URL}/estado").json()["state"]


def _call(client, path, body):
    return client.post(f"{URL}/{path}", json=body, headers=ORIGIN)


def _done(response):
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True
    return response.json()


def _refused(response, message, code=409):
    assert response.status_code == code, response.text
    assert message in response.json()["error"], response.json()["error"]


def _sell(client, *lines, method=CASH, gift=None, payments=None, request_id=None):
    """Cada linha: (artigo, quantidade, preco em centimos)."""
    rows = [dict(zip(("product", "quantity", "price"), line)) for line in lines]
    total = sum(row["price"] * row["quantity"] for row in rows)
    if payments is None:
        keys = {row["name"]: row["id"] for row in _state(client)["methods"]}
        payments = [] if gift is not None else [{"method": keys[method], "amount": total, "tendered": total if method == CASH else None}]
    body = {"request_id": request_id or str(uuid4()), "lines": rows, "payments": payments}
    return _call(client, "venda", body if gift is None else {**body, "gift": gift})


def _stock(factory):
    with factory() as session:
        assert stock_differences(session, IGREJA) == []
        return dict(session.execute(select(CanteenProduct.title, CanteenProduct.stock_quantity)).all())


def _settings(factory, **values):
    with factory() as session:
        row = session.get(CanteenSettings, IGREJA) or CanteenSettings(entity_id=IGREJA)
        session.add(row)
        for name, value in values.items():
            setattr(row, name, value)
        session.commit()


# ###################################################################################
# (1) VENDER ARTIGOS E MENUS
# ###################################################################################
def test_menu_tira_do_stock_os_artigos_que_leva(seller, factory):
    sale = _done(_sell(seller, (MENU, 1, 200), (COFFEE, 2, 50)))["sale"]
    assert (sale["document"], sale["total"], sale["items"]) == ("VC00000001", 300, 3)
    assert _stock(factory) == {"Café": 7, "Bolo": 3, "Água": 0, "Bolos e café": 0}
    with factory() as session:
        costs = dict(session.execute(select(CanteenSaleLine.title, CanteenSaleLine.unit_cost)).all())
    assert costs == {"Bolos e café": Decimal("0.1000"), "Café": Decimal("0.1000")}


def test_anular_um_menu_repoe_o_que_saiu_mesmo_que_o_menu_mude(seller, factory):
    sale = _done(_sell(seller, (MENU, 2, 200)))["sale"]
    with factory() as session:
        save_product(session, IGREJA, ProductInput(title="Bolos e café", price="2,00", items=(
            PackItemInput(WATER, "1"),)), MENU, is_pack=True)
        session.commit()
    enter(seller, ADMIN)
    _done(_call(seller, "anular", {"number": sale["number"], "reason": "Engano", "returned": True}))
    assert _stock(factory) == {"Café": 10, "Bolo": 5, "Água": 0, "Bolos e café": 0}
    assert _state(seller)["cash"]["expected"] == 1000


def test_vende_sem_stock_por_omissao_e_o_custo_fica_desconhecido(seller, factory):
    _done(_sell(seller, (WATER, 2, 80)))
    assert _stock(factory)["Água"] == -2
    with factory() as session:
        assert session.scalars(select(CanteenSaleLine.unit_cost)).one() is None


def test_sem_vender_sem_stock_o_limite_soma_avulso_e_menus(seller, factory):
    _settings(factory, allow_sale_without_stock=False)
    _refused(_sell(seller, (MENU, 2, 200), (CAKE, 2, 100)), "Bolo")
    _refused(_sell(seller, (WATER, 1, 80)), "Água")
    _done(_sell(seller, (MENU, 2, 200), (CAKE, 1, 100)))
    assert _stock(factory)["Bolo"] == 0


def test_repetir_o_pedido_nao_vende_duas_vezes(seller, factory):
    key = str(uuid4())
    first = _done(_sell(seller, (COFFEE, 1, 50), request_id=key))["sale"]
    again = _done(_sell(seller, (COFFEE, 1, 50), request_id=key))["sale"]
    assert first["number"] == again["number"] and _stock(factory)["Café"] == 9


def test_preco_antigo_no_ecra_e_recusado(seller, factory):
    _refused(_sell(seller, (COFFEE, 1, 40)), "preço")
    assert _stock(factory)["Café"] == 10


def test_estado_tem_o_que_o_ecra_precisa_para_os_menus(seller):
    state = _state(seller)
    rows = {row["number"]: row for row in state["products"]}
    assert rows[MENU]["pack"] and {(part["number"], part["quantity"]) for part in rows[MENU]["parts"]} == {
        (CAKE, 2), (COFFEE, 1)}
    assert rows[COFFEE]["parts"] == [{"number": COFFEE, "title": "Café", "quantity": 1}]
    assert state["stock"] == {"1": 10, "2": 5, "3": 0}
    assert state["sell_without_stock"] and state["can_gift"] and len(state["gift_reasons"]) == 3


# ###################################################################################
# (2) OFERTAS
# ###################################################################################
def test_oferta_tira_do_stock_e_nao_conta_como_venda(seller, factory):
    sale = _done(_sell(seller, (MENU, 1, 200), gift="Visitante"))["sale"]
    assert (sale["total"], sale["value"], sale["gift"], sale["payments"]) == (0, 200, "Visitante", [])
    assert _stock(factory)["Bolo"] == 3
    cash = _state(seller)["cash"]
    assert (cash["expected"], cash["sales"], cash["gifts"]) == (1000, 0, 1)
    enter(seller, ADMIN)
    _done(_call(seller, "anular", {"number": sale["number"], "reason": "Engano", "returned": False}))
    assert _stock(factory)["Bolo"] == 5 and _state(seller)["cash"]["gifts"] == 0


def test_oferta_exige_motivo_e_nao_leva_pagamento(seller, factory):
    _refused(_sell(seller, (COFFEE, 1, 50), gift="  "), "motivo")
    keys = {row["name"]: row["id"] for row in _state(seller)["methods"]}
    paid = [{"method": keys[CASH], "amount": 50, "tendered": None}]
    assert _sell(seller, (COFFEE, 1, 50), gift="Visitante", payments=paid).status_code == 409
    assert _sell(seller, (COFFEE, 1, 50), payments=[]).status_code == 409
    assert _stock(factory)["Café"] == 10


def test_ofertas_so_para_quem_edita_quando_se_desliga(seller, factory):
    _settings(factory, sellers_can_gift=False)
    assert _state(seller)["can_gift"] is False
    assert _sell(seller, (COFFEE, 1, 50), gift="Visitante").status_code in (403, 409)
    enter(seller, ADMIN)
    _done(_sell(seller, (COFFEE, 1, 50), gift="Visitante"))


# ###################################################################################
# (3) CAIXA
# ###################################################################################
def test_caixa_fecha_com_compra_paga_da_gaveta(seller, factory):
    _done(_sell(seller, (COFFEE, 4, 50)))
    _done(_sell(seller, (CAKE, 1, 100), method=CARD))
    _done(_call(seller, "movimento", {"kind": "expense", "amount": 350, "notes": "Leite"}))
    cash = _state(seller)["cash"]
    assert (cash["expense"], cash["expected"], cash["sales"]) == (350, 850, 2)
    _refused(_call(seller, "movimento", {"kind": "expense", "amount": 900, "notes": "Pão"}), "")
    pieces, left = {}, 850
    for value in cash_service.DENOMINATIONS:
        pieces[str(value)], left = divmod(left, value)
    closed = _done(_call(seller, "fechar", {
        "number": cash["number"], "expected": 850, "pieces": pieces, "notes": "", "delivered": 0}))
    assert closed["state"]["cash"] is None
    page = enter(seller, ADMIN).get("/cantina/caixa?tab=caixas&editar=1").text
    assert "Compra paga da gaveta" in page and "Leite" in page


def test_credito_exige_cliente_e_recebe_se_depois(seller, factory):
    credit = _state(seller)["credit"]["id"]
    body = {"request_id": str(uuid4()), "lines": [{"product": COFFEE, "quantity": 2, "price": 50}],
            "payments": [{"method": credit, "amount": 100, "tendered": None}]}
    assert _call(seller, "venda", body).status_code == 409
    sale = _done(_call(seller, "venda", {**body, "customer": {"name": "Cliente Um", "phone": "910000001"}}))["sale"]
    assert sale["due"] == 100 and _state(seller)["cash"]["expected"] == 1000
    page = enter(seller, ADMIN).get("/cantina/relatorios?tab=dividas").text
    assert "Cliente Um" in page and "910000001" not in page


# ###################################################################################
# (4) RELATORIOS
# ###################################################################################
def test_relatorios_separam_vendas_e_ofertas(seller, factory):
    _done(_sell(seller, (MENU, 1, 200)))
    _done(_sell(seller, (COFFEE, 1, 50), gift="Visitante"))
    enter(seller, ADMIN)
    sales = seller.get("/cantina/relatorios?tab=vendas").text
    assert "2,00" in sales and "2,50" not in sales
    products = seller.get("/cantina/relatorios?tab=artigos").text
    assert "Bolos e café" in products and "1,90" in products
    gifts = seller.get("/cantina/relatorios?tab=ofertas").text
    assert "Visitante" in gifts and "0,50" in gifts


def test_movimentos_do_stock_dizem_a_venda(seller, factory):
    _done(_sell(seller, (MENU, 1, 200)))
    assert "VC00000001" in enter(seller, ADMIN).get("/cantina/compras?tab=movimentos").text
    with factory() as session:
        assert len(session.scalars(select(CanteenStockMovement).where(CanteenStockMovement.kind == "sale")).all()) == 2
        assert session.scalars(select(CanteenSale)).one().kind == "sale"


def test_vender_bloqueia_o_codigo_de_barras_do_menu_e_do_artigo(seller, factory):
    with factory() as session:
        for number in (COFFEE, MENU):
            session.scalar(select(CanteenProduct).where(CanteenProduct.number == number)).barcode = f"99{number}"
        session.commit()
        menu = session.scalar(select(CanteenProduct).where(CanteenProduct.number == MENU))
        assert not barcode_locked(session, menu)
    _done(_sell(seller, (MENU, 1, 200)))
    with factory() as session:
        for number in (COFFEE, MENU):
            assert barcode_locked(session, session.scalar(select(CanteenProduct).where(CanteenProduct.number == number)))


def test_materia_prima_nao_se_vende_avulsa_mas_sai_num_combo(seller, factory):
    with factory() as session:
        session.scalar(select(CanteenProduct).where(CanteenProduct.number == CAKE)).is_final = False
        session.commit()
    state = _state(seller)
    assert CAKE not in {row["number"] for row in state["products"]} and str(CAKE) in state["stock"]
    _refused(_sell(seller, (CAKE, 1, 100)), "já não está à venda")
    _done(_sell(seller, (MENU, 1, 200)))
    assert _stock(factory)["Bolo"] == 3
