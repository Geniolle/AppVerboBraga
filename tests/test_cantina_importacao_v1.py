"""Cantina: simular e importar a folha. Todos os dados sao inventados. docs/specs/cantina-pos-v1.md, secao 8"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from html import unescape
from io import BytesIO

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select

from appgenesis.models import (
    CanteenList, CanteenPackItem, CanteenProduct, CanteenPurchase, CanteenPurchaseLine, CanteenSale,
)
from appgenesis.modules.canteen.stock import stock_differences

from test_cantina_base_v1 import IGREJA, VENDEDOR, client, enter, factory  # noqa: F401 - client e factory sao fixtures

URL = "/cantina/catalogo/importar"
ORIGIN = {"Origin": "http://testserver"}
COFFEE, CAKE, WATER = 2990000000017.0, 2990000000024.0, "2990000000031"
HEADS = {
    "VC_PRODUTOS": ["ID_TABLE", "ARTIGO", "MARCA", "PESO/VOLUME", "CATEGORIA", "EAN", "IMG PRODUTO", "STATUS"],
    "VC_STOCK": ["ID_TABLE", "ARTIGO", "EAN", "STOCK ATUAL", "PREÇO DE VENDA"],
    "VC_PACK": [
        "ID_TABLE", "MENU COMBINADO", "PRODUTO1", "EAN1", "QUANTIDADE1", "PRODUTO2", "EAN2", "QUANTIDADE2", "ATIVO",
        "PREÇO FINAL",
    ],
    "VC_COMPRAS": [
        "ID_TABLE", "DATA DA COMPRA", "FORMA DE PAGAMENTO", "Nª FACTURA", "FORNECEDOR", "ARTIGO", "EAN", "QUANTIDADE",
        "VALOR PAGO", "QUANTIDADE DE UNIDADES", "PREÇO DE VENDA", "USEREMAIL",
    ],
    "VC_VENDAS": ["ID_INTERNO", "DATA", "VALOR A PAGAR", "FORMA DE PAGAMENTO", "NOME", "STATUS DA TESOURARIA"],
}
DAY = datetime(2026, 9, 6)
PRODUCTS = [
    [1, "Café", "Marca A", "1", "ALIMENTOS", COFFEE, "VC_PRODUTOS_Images/Café.IMG.1.png", "OK"],
    [2, "Bolo", "marca a", "Fatia", "ALIMENTOS", CAKE, "", "OK"],
    [3, "Água", "Marca B", "33 cl", "BEBIDAS", WATER, "", "OK"],
]
STOCK = [[1, "Café", COFFEE, -9, 0.5], [2, "Bolo", CAKE, 3, 1], [3, "Água", WATER, 0, None]]
PACKS = [
    [1, "Bolo + Café", "Bolo: Marca A: Fatia: ALIMENTOS", str(int(CAKE)), 2, "Café: Marca A: 1: ALIMENTOS", COFFEE, 1, True, 2],
    [2, "Antigo", "Bolo: Marca A: Fatia: ALIMENTOS", CAKE, 1, None, None, None, False, 1],
]
PURCHASES = [
    [10, DAY, "PAGAMENTO ÚNICO", "F 1", "Loja", "Café: Marca A: 1: ALIMENTOS", COFFEE, 2, 4.8, 48, 0.5, "x@secreto.invalid"],
    [11, DAY, "PAGAMENTO ÚNICO", "F 1", "Loja", "Água: Marca B: 33 cl: BEBIDAS", WATER, 1, 2.4, 24, None, ""],
    [12, DAY, "DOAÇÃO", None, "Membro", "Bolo: Marca A: Fatia: ALIMENTOS", CAKE, 1, None, 20, 1, ""],
    [13, DAY, "PAGAMENTO ÚNICO", None, "Loja", "Pão: caseiro: 1: ALIMENTOS", 2990000000048.0, 1, 3, 10, 1.5, ""],
]
SALES = [["S1", DAY, 1, "CRÉDITO", "Pessoa Secreta", "PENDENTE"], ["S2", DAY, 9, "TPA", "Pessoa Secreta", ""]]


def _sheet(**changes):
    rows = {"VC_PRODUTOS": PRODUCTS, "VC_STOCK": STOCK, "VC_PACK": PACKS, "VC_COMPRAS": PURCHASES, "VC_VENDAS": SALES}
    book = Workbook()
    book.remove(book.active)
    for name, head in HEADS.items():
        page = book.create_sheet(name)
        for row in (head, *(rows | changes)[name]):
            page.append(list(row))
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _send(client, content, confirm=""):
    return client.post(
        URL, data={"confirmar": confirm} if confirm else {}, files={"folha": ("folha.xlsx", content)}, headers=ORIGIN)


def _import(client, content):
    simulated = _send(client, content)
    assert simulated.status_code == 200, simulated.text[:2000]
    mark = re.search(r'data-import-confirm="([0-9a-f]{64})"', simulated.text)
    assert mark, simulated.text[:2000]
    done = _send(client, content, mark.group(1))
    assert "Importação concluída" in done.text, done.text[:2000]
    return unescape(done.text)


def _count(factory, model):
    with factory() as session:
        return session.scalar(select(func.count()).select_from(model))


@pytest.fixture()
def admin(client):
    return enter(client)


def test_simular_nao_grava_e_nao_mostra_pessoas(admin, factory):
    lists = _count(factory, CanteenList)
    html = unescape(_send(admin, _sheet()).text)
    assert "Simulação" in html and "Pessoa Secreta" not in html and "secreto.invalid" not in html
    assert "S1" in html and "S2" not in html  # so as vendas a credito
    assert [_count(factory, model) for model in (CanteenProduct, CanteenPurchase, CanteenSale)] == [0, 0, 0]
    assert _count(factory, CanteenList) == lists


def test_importar_cria_artigos_menus_e_compras(admin, factory):
    html = _import(admin, _sheet())
    with factory() as session:
        rows = {row.title: row for row in session.scalars(select(CanteenProduct))}
        assert set(rows) == {"Café", "Bolo", "Água", "Pão", "Bolo + café"}
        assert [(rows[name].stock_quantity, rows[name].average_cost) for name in ("Café", "Bolo", "Água", "Pão")] == [
            (48, Decimal("0.1000")), (20, 0), (24, Decimal("0.1000")), (10, Decimal("0.3000"))]
        assert rows["Café"].barcode == "2990000000017" and rows["Café"].price == Decimal("0.50")
        # A mesma marca com outras maiusculas e uma so.
        assert rows["Café"].brand_id == rows["Bolo"].brand_id
        # Sem preco: nao se vende, mas a compra dela entrou.
        assert not rows["Água"].is_active and rows["Pão"].is_active
        # So nas compras: materia-prima.
        assert {name for name, row in rows.items() if not row.is_final} == {"Pão"}
        assert rows["Bolo + café"].is_pack and rows["Bolo + café"].price == 2
        parts = session.execute(select(CanteenPackItem.product_id, CanteenPackItem.quantity)).all()
        assert set(map(tuple, parts)) == {(rows["Bolo"].id, 2), (rows["Café"].id, 1)}
        purchases = session.scalars(select(CanteenPurchase).order_by(CanteenPurchase.number)).all()
        assert [(row.supplier_name, row.invoice_number, row.is_donation) for row in purchases] == [
            ("Loja", "F 1", False), ("Membro", None, True), ("Loja", None, False)]
        line = session.scalars(select(CanteenPurchaseLine).where(CanteenPurchaseLine.import_key == "10")).one()
        assert (line.packages, line.units_per_package, line.total) == (2, 24, Decimal("4.80"))
        assert stock_differences(session, IGREJA) == []
    assert "O artigo não está no separador VC_PRODUTOS" in html and "O combo está inativo na folha" in html


def test_importar_outra_vez_nao_repete(admin, factory):
    content = _sheet()
    _import(admin, content)
    before = [_count(factory, model) for model in (CanteenProduct, CanteenPurchase, CanteenList)]
    again = unescape(_send(admin, content).text)
    assert "Não há nada novo para gravar" in again
    assert [_count(factory, model) for model in (CanteenProduct, CanteenPurchase, CanteenList)] == before


def test_o_que_falta_fica_de_fora_com_a_linha_da_folha(admin, factory):
    bad = [
        [20, DAY, "PAGAMENTO ÚNICO", None, "Loja", "Café: Marca A: 1: ALIMENTOS", COFFEE, 1, None, 10, 0.5, ""],
        [21, None, "DOAÇÃO", None, "Membro", "Café: Marca A: 1: ALIMENTOS", COFFEE, 1, None, 10, 0.5, ""],
        [22, DAY, "DOAÇÃO", None, "Membro", "Café: Marca A: 1: ALIMENTOS", None, 1, None, 10, 0.5, ""],
    ]
    html = _import(admin, _sheet(VC_COMPRAS=bad))
    assert "VC_COMPRAS, linha 2" in html and "Falta o VALOR PAGO" in html
    assert "VC_COMPRAS, linha 3" in html and "Data da compra inválida" in html
    with factory() as session:
        # Sem EAN, vale o rotulo.
        assert session.scalars(select(CanteenPurchaseLine.import_key)).all() == ["22"]
    # Corrigida a folha, entram so as que faltavam, e a fatura que ja existe nao trava.
    _import(admin, _sheet(VC_COMPRAS=[
        [20, DAY, "PAGAMENTO ÚNICO", "F 9", "Loja", "Café", COFFEE, 1, 1, 10, 0.5, ""], bad[2]]))
    _import(admin, _sheet(VC_COMPRAS=[
        [20, DAY, "PAGAMENTO ÚNICO", "F 9", "Loja", "Café", COFFEE, 1, 1, 10, 0.5, ""], bad[2],
        [23, DAY, "PAGAMENTO ÚNICO", "F 9", "Loja", "Café", COFFEE, 1, 1, 10, 0.5, ""]]))
    assert _count(factory, CanteenPurchaseLine) == 3


def test_artigo_sem_ean_nao_entra(admin, factory):
    rows = [*PRODUCTS, [4, "Sumo", "Marca B", "1 l", "BEBIDAS", None, "", "OK"]]
    html = _import(admin, _sheet(VC_PRODUTOS=rows))
    assert "VC_PRODUTOS, linha 5" in html and "Indique o código de barras." in html
    with factory() as session:
        assert session.scalar(select(CanteenProduct).where(CanteenProduct.title == "Sumo")) is None


def test_a_folha_mudou_depois_da_simulacao(admin, factory):
    html = _send(admin, _sheet(), "0" * 64).text
    assert "Nada foi gravado" in html and _count(factory, CanteenProduct) == 0


def test_so_importa_quem_cria_no_catalogo_e_nas_compras(client, factory):
    enter(client, VENDEDOR)
    assert _send(client, _sheet()).status_code == 403
