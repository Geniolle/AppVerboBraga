"""Livraria, etapa 3: o stock e igual a soma dos movimentos. docs/specs/livraria-pos-v1.md"""

from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from appgenesis.models import BookstoreProduct, BookstorePurchase, BookstoreStockMovement
from appgenesis.modules.bookstore.purchases import today
from appgenesis.modules.bookstore.stock import stock_differences
from appgenesis.services import access_filter

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, OUTRA, SEM_PERFIL, VENDEDOR, client, factory,
)

URL = "/livraria/compras"
ORIGIN = {"Origin": "http://testserver"}
DAY = "2026-01-15"


@pytest.fixture()
def admin(client, factory):
    with factory() as session:
        session.add_all([
            BookstoreProduct(entity_id=IGREJA, number=1, title="Livro A", price=10),
            BookstoreProduct(entity_id=IGREJA, number=2, title="Livro B", price=20),
            BookstoreProduct(entity_id=IGREJA, number=3, title="Livro inativo", price=5, is_active=False),
            BookstoreProduct(entity_id=OUTRA, number=9, title="Segredo", price=5),
        ])
        session.commit()
    client.get(f"/test-login/{ADMIN}/{IGREJA}")
    return client


def _post(client, operation, key="", **data):
    params = {"editar": key} if key else {}
    return client.post(URL, params=params, data={"operacao": operation, **data}, headers=ORIGIN)


def _buy(client, *lines, supplier="Editora X", day=DAY, invoice=""):
    """Cada linha: (livro, quantidade, preco de capa, desconto)."""
    columns = [list(column) for column in zip(*lines)] or [[], [], [], []]
    return _post(
        client, "comprar", fornecedor=supplier, data=day, fatura=invoice,
        livro=columns[0], quantidade=columns[1], preco_capa=columns[2], desconto=columns[3])


def _count(client, *rows, reason="Contagem"):
    """Cada linha: (livro, stock visto, contado, custo)."""
    columns = [list(column) for column in zip(*rows)]
    return _post(
        client, "contar", motivo=reason, livro=columns[0], visto=columns[1], contado=columns[2], custo=columns[3])


def _saved(response, message=""):
    assert response.status_code == 303, response.text[:3000]
    assert "success=" in response.headers["location"], response.headers["location"]
    assert message in response.headers["location"]


def _refused(response, message):
    assert response.status_code == 422, response.headers.get("location")
    alert = re.search(r'role="alert">(.*?)</p>', response.text)
    assert alert and message in alert.group(1), alert


def _stock(factory, number=1):
    """Stock e custo medio, com a prova de que o stock e a soma dos movimentos."""
    with factory() as session:
        assert stock_differences(session, IGREJA) == []
        book = session.scalars(select(BookstoreProduct).where(
            BookstoreProduct.entity_id == IGREJA, BookstoreProduct.number == number)).one()
        return book.stock_quantity, book.average_cost


def _kinds(factory):
    with factory() as session:
        return list(session.execute(select(BookstoreStockMovement.kind, BookstoreStockMovement.quantity)
                                    .order_by(BookstoreStockMovement.id)))


# ###################################################################################
# (1) PRONTO QUANDO: O STOCK E A SOMA DOS MOVIMENTOS
# ###################################################################################
def test_comprar_perder_oferecer_contar_e_anular(admin, factory):
    _saved(_buy(admin, ("1", "10", "10,00", "40"), ("2", "3", "20", "")))
    assert _stock(factory) == (10, Decimal("6")) and _stock(factory, 2) == (3, Decimal("20"))
    _saved(_buy(admin, ("1", "10", "10", "20")))
    assert _stock(factory) == (20, Decimal("7"))
    _saved(_post(admin, "saida", livro="1", quantidade="2", tipo="loss", motivo="Molhados"))
    _saved(_post(admin, "saida", livro="1", quantidade="1", tipo="gift", motivo="Visitante"))
    assert _stock(factory) == (17, Decimal("7"))
    _saved(_count(admin, ("1", "17", "18", ""), ("2", "3", "1", ""), ("3", "0", "", "")), "2+livros+acertados")
    assert _stock(factory) == (18, Decimal("7")) and _stock(factory, 2) == (1, Decimal("20"))
    _saved(_post(admin, "anular", "2", motivo="Enganei-me"))
    # Sem a segunda compra, o custo volta ao da primeira.
    assert _stock(factory) == (8, Decimal("6"))
    assert _kinds(factory) == [
        ("purchase", 10), ("purchase", 3), ("purchase", 10), ("loss", -2), ("gift", -1),
        ("adjustment", 1), ("adjustment", -2), ("purchase_void", -10)]
    page = admin.get(URL, params={"tab": "movimentos"}).text
    assert "Compra anulada" in page and "Compra 2 · Enganei-me" in page and "Visitante" in page
    only = admin.get(URL, params={"tab": "movimentos", "livro": "2"}).text
    assert "Só de <strong>Livro B</strong>" in only and "Visitante" not in only


def test_custo_com_quatro_casas_e_media_sem_perder_centimos(admin, factory):
    _saved(_buy(admin, ("1", "3", "9,99", "33,33")))
    assert _stock(factory)[1] == Decimal("6.6603")
    _saved(_buy(admin, ("1", "1", "1", "")))
    assert _stock(factory)[1] == Decimal("5.2452")  # (3 x 6,6603 + 1) / 4 = 5,245225


def test_o_mesmo_livro_em_duas_linhas(admin, factory):
    _saved(_buy(admin, ("1", "1", "10", "0"), ("1", "3", "10", "100")))
    assert _stock(factory) == (4, Decimal("2.5"))
    _saved(_post(admin, "anular", "1", motivo="Erro"))
    assert _stock(factory) == (0, Decimal("0"))


def test_o_custo_de_uma_compra_anulada_nao_sobrevive_na_contagem(admin, factory):
    _saved(_buy(admin, ("1", "10", "100", "")))
    _saved(_count(admin, ("1", "10", "11", "")))
    _saved(_post(admin, "anular", "1", motivo="Preço errado"))
    assert _stock(factory) == (1, Decimal("0"))
    # Sem custo conhecido, a contagem volta a pedi-lo.
    _refused(_count(admin, ("1", "1", "2", "")), "custo de Livro A")
    _saved(_count(admin, ("1", "1", "2", "8")))
    assert _stock(factory) == (2, Decimal("8"))


def test_a_compra_certa_nao_se_mistura_com_o_custo_da_anulada(admin, factory):
    _saved(_buy(admin, ("1", "10", "100", "")))
    _saved(_count(admin, ("1", "10", "11", "")))
    _saved(_post(admin, "anular", "1", motivo="Preço errado"))
    _saved(_buy(admin, ("1", "10", "10", "")))
    assert _stock(factory) == (11, Decimal("10"))


# ###################################################################################
# (2) CORRIGIR UMA COMPRA
# ###################################################################################
def test_corrigir_uma_compra_de_onde_ja_sairam_livros(admin, factory):
    _saved(_buy(admin, ("1", "10", "100", ""), invoice="F1"))
    _saved(_post(admin, "saida", livro="1", quantidade="4", tipo="gift", motivo="Oferta"))
    _refused(_buy(admin, ("1", "10", "10", ""), invoice="f1", supplier="EDITORA X"), "já está na compra 1")
    _saved(_post(admin, "anular", "1", motivo="Preço errado"), "Stock+negativo")
    assert _stock(factory)[0] == -4
    form = admin.get(URL, params={"copiar": "1"}).text
    assert 'value="Editora X"' in form and 'value="100,00"' in form and " open>" in form
    _saved(_buy(admin, ("1", "10", "10", ""), invoice="F1"))
    assert _stock(factory) == (6, Decimal("10"))


def test_so_o_cabecalho_se_altera(admin, factory):
    _saved(_buy(admin, ("1", "2", "10", ""), invoice="F1"))
    _saved(_buy(admin, ("1", "2", "10", ""), invoice="F2"))
    data = {"fornecedor": "Editora X", "data": "2026-01-10", "notas": "Entregue em mão"}
    _refused(_post(admin, "editar", "2", fatura="F1", **data), "compra 1")
    _saved(_post(admin, "editar", "2", fatura="F3", quantidade="99", **data))
    with factory() as session:
        purchase = session.scalars(select(BookstorePurchase).where(BookstorePurchase.number == 2)).one()
        assert (purchase.invoice_number, purchase.notes) == ("F3", "Entregue em mão")
    assert _stock(factory)[0] == 4


def test_anulada_nao_se_altera_nem_se_anula_outra_vez(admin, factory):
    _saved(_buy(admin, ("1", "2", "10", "")))
    assert "error=" in _post(admin, "anular", "1", motivo=" ").headers["location"]
    _saved(_post(admin, "anular", "1", motivo="Erro"))
    assert "error=" in _post(admin, "anular", "1", motivo="Outra vez").headers["location"]
    _refused(_post(admin, "editar", "1", fornecedor="Y", data=DAY), "anulada")
    assert _stock(factory)[0] == 0 and len(_kinds(factory)) == 2
    page = admin.get(URL, params={"editar": "1"}).text
    assert "Motivo: Erro" in page and "Sem compras ativas." in page and 'value="anular"' not in page


# ###################################################################################
# (3) DADOS RECUSADOS
# ###################################################################################
@pytest.mark.parametrize("lines,change,message", [
    ([], {}, "pelo menos um livro"),
    ([("", "2", "10", "")], {}, "livros da lista"),
    ([("9", "2", "10", "")], {}, "livros da lista"),
    ([("3", "2", "10", "")], {}, "inativo"),
    ([("1", "0", "10", "")], {}, "Linha 1, Livro A: A quantidade"),
    ([("1", "1,5", "10", "")], {}, "quantidade"),
    ([("1", "2", "", "")], {}, "preço de capa"),
    ([("1", "2", "10", "101")], {}, "desconto"),
    ([("1", "2", "10", "")], {"supplier": " "}, "fornecedor"),
    ([("1", "2", "10", "")], {"day": ""}, "data"),
    ([("1", "2", "10", "")], {"day": (today() + timedelta(days=2)).isoformat()}, "futuro"),
])
def test_compra_recusada_nao_grava_nada(admin, factory, lines, change, message):
    _refused(_buy(admin, *lines, **change), message)
    assert _kinds(factory) == [] and _stock(factory) == (0, Decimal("0"))
    with factory() as session:
        assert session.scalars(select(BookstorePurchase)).all() == []


def test_erro_devolve_todas_as_linhas_e_ignora_as_vazias(admin, factory):
    response = _buy(admin, ("1", "7", "11,11", "5"), ("", "", "", ""), ("2", "x", "22,22", ""))
    _refused(response, "Linha 2, Livro B")
    assert 'value="11,11"' in response.text and 'value="22,22"' in response.text
    assert response.text.count("data-purchase-line>") == 3  # duas escritas e a do modelo


def test_formulario_incompleto(admin, factory):
    response = _post(admin, "comprar", fornecedor="X", data=DAY, livro=["1", "2"], quantidade=["1"])
    assert response.status_code == 400 and _kinds(factory) == []


def test_saida_nao_passa_do_stock(admin, factory):
    _saved(_buy(admin, ("1", "2", "10", "")))
    _refused(_post(admin, "saida", livro="1", quantidade="3", tipo="loss", motivo="X"), "só há 2")
    _refused(_post(admin, "saida", livro="1", quantidade="1", tipo="loss", motivo=""), "motivo")
    _refused(_post(admin, "saida", livro="1", quantidade="1", tipo="sale", motivo="X"), "tipo")
    _refused(_post(admin, "saida", livro="9", quantidade="1", tipo="loss", motivo="X"), "livros da lista")
    assert _stock(factory)[0] == 2


def test_contagem_pede_custo_a_quem_nao_tem_e_recusa_stock_que_mudou(admin, factory):
    response = _count(admin, ("1", "0", "5", ""), ("2", "0", "4", "8"))
    _refused(response, "custo de Livro A")
    assert 'value="8"' in response.text and _stock(factory, 2)[0] == 0
    _saved(_count(admin, ("1", "0", "5", "3,50")), "1+livro+acertado.")
    assert _stock(factory) == (5, Decimal("3.5"))
    _refused(_count(admin, ("1", "0", "6", "")), "Livro A (agora 5)")
    # Todos os que mudaram, antes de qualquer outro erro, e o campo deles volta vazio.
    _saved(_buy(admin, ("2", "1", "7", "")))
    response = _count(admin, ("1", "0", "61", ""), ("2", "0", "62", ""), reason="")
    _refused(response, "Livro A (agora 5), Livro B (agora 1)")
    assert 'value="61"' not in response.text and 'value="62"' not in response.text
    _refused(_count(admin, ("1", "5", "", "")), "pelo menos um livro")
    _refused(_count(admin, ("1", "5", "6", ""), reason=""), "motivo")
    _saved(_count(admin, ("1", "5", "5", "")), "certo")
    assert len(_kinds(factory)) == 2


def test_contagem_de_uma_estante_grande(admin, factory):
    with factory() as session:
        session.add_all([
            BookstoreProduct(entity_id=IGREJA, number=number, title=f"T{number}", price=1) for number in range(100, 900)])
        session.commit()
    _saved(_count(admin, *((str(number), "0", "1", "2") for number in range(100, 900))), "800+livros")


# ###################################################################################
# (4) PERMISSOES E ENTIDADES
# ###################################################################################
@pytest.mark.parametrize("level,allowed", [
    ("v2:exibir", set()),
    ("v2:exibir,criar", {"comprar", "saida"}),
    ("v2:exibir,editar", {"editar", "contar"}),
    ("v2:exibir,eliminar", {"anular"}),
])
def test_cada_acao_so_com_a_sua_permissao(admin, factory, monkeypatch, level, allowed):
    _saved(_buy(admin, ("1", "5", "10", "")))
    profiles = [{"key": "p", "status": "ativo", "menu_origin": "livraria_compras", "authorization_level": level}]
    functions = [{"key": "f", "status": "ativo", "authorization_profiles": ["p"], "user_ids": [VENDEDOR]}]
    monkeypatch.setattr(access_filter.FunctionsAdminRepository, "list_rows", lambda self, s, context=None: functions)
    monkeypatch.setattr(
        access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda self, s, context=None: profiles)
    admin.get(f"/test-login/{VENDEDOR}/{IGREJA}")
    page = "".join(admin.get(URL, params=params).text for params in (
        {"editar": "1"}, {"tab": "inventario"}, {"tab": "movimentos"}))
    for operation, response in (
        ("comprar", lambda: _buy(admin, ("2", "1", "10", ""))),
        ("saida", lambda: _post(admin, "saida", livro="1", quantidade="1", tipo="loss", motivo="X")),
        ("editar", lambda: _post(admin, "editar", "1", fornecedor="Y", data=DAY)),
        ("contar", lambda: _count(admin, ("1", "5", "4", ""))),
        ("anular", lambda: _post(admin, "anular", "1", motivo="X")),
    ):
        if operation != "editar":  # o formulario da compra abre so para ler
            assert (f'name="operacao" value="{operation}"' in page) == (operation in allowed), operation
        result = response()
        if operation in allowed:
            _saved(result)
        else:
            assert result.status_code == 403 and "Não tem permissão para esta ação." in result.text


def test_outra_entidade_sem_menu_e_sem_login(admin, factory):
    with factory() as session:
        session.add(BookstorePurchase(
            entity_id=OUTRA, number=7, supplier_name="Fornecedor secreto", purchased_on=today(),
            created_by_user_id=1, created_by_name="X"))
        session.commit()
    pages = [admin.get(URL, params=params).text for params in (
        {"editar": "7"}, {"copiar": "7"}, {"tab": "inventario"}, {"tab": "movimentos", "livro": "9"})]
    assert not any("Segredo" in page or "secreto" in page for page in pages)
    assert "error=" in _post(admin, "anular", "7", motivo="X").headers["location"]
    assert "error=" in _post(admin, "editar", "7", fornecedor="Y", data=DAY).headers["location"]
    admin.get(f"/test-login/{SEM_PERFIL}/{IGREJA}")
    assert _buy(admin, ("1", "1", "10", "")).status_code == 403
    admin.cookies.clear()
    assert _buy(admin, ("1", "1", "10", "")).headers["location"].startswith("/login")


def test_livro_inativo_com_stock_continua_no_inventario(admin, factory):
    _saved(_buy(admin, ("1", "2", "10", "")))
    with factory() as session:
        session.scalars(select(BookstoreProduct).where(
            BookstoreProduct.number == 1, BookstoreProduct.entity_id == IGREJA)).one().is_active = False
        session.commit()
    page = admin.get(URL, params={"tab": "inventario"}).text
    assert "Livro A" in page and "Livro inativo" not in page and "<strong>20,00 €</strong>" in page


def test_avisa_se_o_stock_nao_bater_com_os_movimentos(admin, factory):
    assert "não bate" not in admin.get(URL).text
    with factory() as session:
        session.scalars(select(BookstoreProduct).where(BookstoreProduct.number == 1)).one().stock_quantity = 3
        session.commit()
    assert "Livro A (3 em vez de 0)" in admin.get(URL).text


def test_valor_zero_nunca_tem_sinal():
    from appgenesis.routes.bookstore.values import money

    assert money(-3 * Decimal("0")) == money(Decimal("-0.001")) == "0,00 €"
    assert money(Decimal("-1234.5")) == "-1 234,50 €"
