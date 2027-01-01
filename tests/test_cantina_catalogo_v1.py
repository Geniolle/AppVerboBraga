"""Cantina: formularios do Catalogo, das Compras e das Definicoes. docs/specs/cantina-pos-v1.md"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from appgenesis.models import CanteenList, CanteenProduct, CanteenPurchase, CanteenPurchaseLine
from appgenesis.modules.canteen.catalog import PackItemInput, ProductInput, save_item, save_product
from appgenesis.modules.canteen.purchases import today

from test_cantina_base_v1 import IGREJA, VENDEDOR, client, enter, factory  # noqa: F401 - client e factory sao fixtures

CATALOG, STOCK, CASH = "/cantina/catalogo", "/cantina/compras", "/cantina/caixa"


def _post(client, url, data):
    return client.post(url, data=data, headers={"Origin": "http://testserver"})


def _saved(response):
    assert response.status_code == 303, response.text
    assert "success=" in response.headers["location"], response.headers["location"]


def _product(client, name, price="1,00", **values):
    _saved(_post(client, f"{CATALOG}?tab=artigos", {"nome": name, "preco": price, **values}))


def _row(factory, title):
    with factory() as session:
        return session.scalar(select(CanteenProduct).where(CanteenProduct.title == title))


# ###################################################################################
# (1) ARTIGOS E MENUS
# ###################################################################################
def test_criar_artigo_com_marca_e_peso(client, factory):
    enter(client)
    _saved(_post(client, f"{CATALOG}?tab=marcas", {"nome": "Compal"}))
    with factory() as session:
        brand = session.scalar(select(CanteenList.id).where(CanteenList.kind == "brand"))
    _product(client, "Sumo", "1,20", marca=str(brand), peso="200 ml", codigo_barras="2990001")
    row = _row(factory, "Sumo")
    assert (row.price, row.size, row.barcode, row.brand_id) == (Decimal("1.20"), "200 ml", "2990001", brand)
    assert "Compal 200 ml" in client.get(CATALOG).text
    repeated = _post(client, f"{CATALOG}?tab=artigos", {"nome": "Outro", "preco": "1", "codigo_barras": "2990001"})
    assert repeated.status_code == 422 and "já usado em Sumo" in repeated.text and 'value="Outro"' in repeated.text


def test_criar_menu_e_proteger_os_artigos_que_leva(client, factory):
    enter(client)
    _product(client, "Café", "0,50")
    _product(client, "Bolo", "1,00")
    menu = {"nome": "Bolo e café", "preco": "1,20", "artigo": ["1", "2", ""], "quantidade": ["1", "1", "1"]}
    _saved(_post(client, f"{CATALOG}?tab=menus", menu))
    page = client.get(f"{CATALOG}?tab=menus&editar=3").text
    assert "1 × Bolo + 1 × Café" in page and "Avulso: 1,50" in page
    refused = _post(client, f"{CATALOG}?tab=artigos&editar=1", {"nome": "Café", "preco": "0,50", "estado": "inativo"})
    assert refused.status_code == 422 and "faz parte do menu" in refused.text
    empty = _post(client, f"{CATALOG}?tab=menus", {"nome": "Vazio", "preco": "1", "artigo": [""], "quantidade": ["1"]})
    assert empty.status_code == 422 and "Um menu leva" in empty.text
    # Um menu nao se abre nem se grava como artigo.
    assert _post(client, f"{CATALOG}?tab=artigos&editar=3", {"nome": "X", "preco": "1"}).status_code in (303, 422)
    assert _row(factory, "Bolo e café").is_pack


def test_quem_so_vende_nao_abre_o_catalogo(client, factory):
    enter(client, VENDEDOR)
    assert _post(client, f"{CATALOG}?tab=artigos", {"nome": "X", "preco": "1"}).status_code == 403
    assert _post(client, f"{STOCK}?tab=compras", {"operacao": "comprar"}).status_code == 403


# ###################################################################################
# (2) COMPRAS, DOACOES E INVENTARIO
# ###################################################################################
def _buy(client, rows, **header):
    product, packages, units, paid = zip(*rows)
    return _post(client, f"{STOCK}?tab=compras", {
        "operacao": "comprar", "fornecedor": "Loja", "data": today().isoformat(), **header,
        "artigo": product, "quantidade": packages, "unidades": units, "valor": paid,
    })


def test_uma_caixa_de_24_da_o_custo_de_cada_uma(client, factory):
    enter(client)
    _product(client, "Água")
    _saved(_buy(client, [("1", "2", "24", "4,80"), ("", "", "1", "")]))
    row = _row(factory, "Água")
    assert (row.stock_quantity, row.average_cost) == (48, Decimal("0.1000"))
    assert "48" in client.get(f"{STOCK}?tab=compras&editar=1").text


def test_doacao_entra_a_custo_zero(client, factory):
    enter(client)
    _product(client, "Bolo")
    _saved(_buy(client, [("1", "1", "20", "")], doacao="sim"))
    row = _row(factory, "Bolo")
    assert (row.stock_quantity, row.average_cost) == (20, 0)
    with factory() as session:
        assert session.scalars(select(CanteenPurchase)).one().is_donation
    assert "Doação" in client.get(f"{STOCK}?tab=compras").text
    missing = _buy(client, [("1", "1", "20", "")])
    assert missing.status_code == 422 and "registe uma doação" in missing.text and 'value="20"' in missing.text


def test_anular_uma_compra_tira_do_stock_e_fica_no_historico(client, factory):
    enter(client)
    _product(client, "Água")
    _saved(_buy(client, [("1", "1", "10", "1,00")]))
    _saved(_post(client, f"{STOCK}?tab=compras&editar=1", {"operacao": "anular", "motivo": "Engano"}))
    assert _row(factory, "Água").stock_quantity == 0
    assert "Registar de novo" in client.get(f"{STOCK}?tab=compras&editar=1").text
    copied = client.get(f"{STOCK}?tab=compras&copiar=1").text
    assert 'value="10" data-line-units' in copied
    with factory() as session:
        assert session.scalars(select(CanteenPurchaseLine)).one().quantity == 10


def test_contar_sem_saber_o_custo(client, factory):
    enter(client)
    _product(client, "Água")
    _saved(_post(client, f"{STOCK}?tab=inventario", {
        "operacao": "contar", "motivo": "Contagem", "artigo": ["1"], "visto": ["0"], "contado": ["7"], "custo": [""]}))
    row = _row(factory, "Água")
    assert (row.stock_quantity, row.average_cost) == (7, None)
    assert "1 sem custo conhecido" in client.get(f"{STOCK}?tab=inventario").text


def test_perda_sai_do_stock(client, factory):
    enter(client)
    _product(client, "Água")
    _saved(_buy(client, [("1", "1", "10", "1,00")]))
    page = client.get(f"{STOCK}?tab=movimentos").text
    kind = "loss" if 'value="loss"' in page else page.split('name="tipo"')[1].split('value="')[2].split('"')[0]
    _saved(_post(client, f"{STOCK}?tab=movimentos", {
        "operacao": "saida", "artigo": ["1"], "quantidade": ["3"], "tipo": kind, "motivo": "Fora de prazo"}))
    assert _row(factory, "Água").stock_quantity == 7


# ###################################################################################
# (3) DEFINICOES
# ###################################################################################
def test_margem_da_o_preco_sugerido(client, factory):
    enter(client)
    _product(client, "Água")
    _saved(_buy(client, [("1", "1", "10", "2,00")]))
    _saved(_post(client, f"{CASH}/definicoes", {
        "limite": "5", "loja": "Verbo Café", "sem_stock": "nao", "ofertas": "sim", "margem": "100"}))
    page = client.get(f"{CATALOG}?tab=artigos&editar=1").text
    assert "Preço sugerido com 100 % de margem: 0,40" in page
    state = client.get("/cantina/pos/estado").json()["state"]
    assert state["sell_without_stock"] is False and state["receipt"]["entity"] == "Verbo Café"
    wrong = _post(client, f"{CASH}/definicoes", {"limite": "500", "margem": "100", "loja": "X"})
    assert wrong.status_code == 422 and 'value="500"' in wrong.text
    assert IGREJA


def test_os_nomes_ficam_todos_escritos_da_mesma_forma(factory):
    with factory() as session:
        brand = save_item(session, IGREJA, "brand", "PINGO DOCE")
        coffee = save_product(session, IGREJA, ProductInput(
            title="CAFÉ com LEITE", price="1", size="25CL", brand_id=str(brand.id)))
        menu = save_product(session, IGREJA, ProductInput(
            title="PÃO DE QUEIJO + CAFÉ", price="2", items=(PackItemInput(coffee.number, "1"),)), is_pack=True)
        assert (brand.name, coffee.title, coffee.size) == ("Pingo Doce", "Café com leite", "25cl")
        assert menu.title == "Pão de queijo + café"
