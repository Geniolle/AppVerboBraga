"""Livraria, etapa 5: um culto fecha com diferenca zero. docs/specs/livraria-pos-v1.md"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from appgenesis.models import (
    BookstoreCashMovement, BookstoreCashSession, BookstorePaymentMethod, BookstoreProduct, BookstoreSale,
    BookstoreSaleLine, BookstoreSettings,
)
from appgenesis.modules.bookstore import cash as cash_service
from appgenesis.modules.bookstore.stock import Actor, add_movement, stock_differences
from appgenesis.services import access_filter

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, OUTRA, SEM_PERFIL, VENDEDOR, client, factory,
)

URL, CASH_URL = "/livraria/pos", "/livraria/caixa"
ORIGIN = {"Origin": "http://testserver"}
CASH, CARD, MBWAY = "Dinheiro", "Cartão", "MB WAY"


def _enter(client, user_id=VENDEDOR, entity_id=IGREJA):
    client.get(f"/test-login/{user_id}/{entity_id}")
    return client


@pytest.fixture()
def seller(client, factory):
    """Quem vende so tem o menu Ponto de venda, com Exibir e Criar."""
    with factory() as session:
        session.add_all([
            BookstoreProduct(entity_id=IGREJA, number=1, title="Livro A", price=Decimal("7.89"), stock_quantity=0),
            BookstoreProduct(entity_id=IGREJA, number=2, title="Livro B", price=20, stock_quantity=0),
            BookstoreProduct(entity_id=IGREJA, number=3, title="Livro inativo", price=5, is_active=False),
            BookstoreProduct(entity_id=OUTRA, number=9, title="Segredo", price=5),
        ])
        session.commit()
        for number, quantity, cost in ((1, 10, 4), (2, 3, 12)):
            row = session.scalar(select(BookstoreProduct).where(
                BookstoreProduct.entity_id == IGREJA, BookstoreProduct.number == number))
            row.average_cost = cost
            add_movement(session, row, "adjustment", quantity, Actor(ADMIN, "Teste"), reason="Inicial")
        session.commit()
    return _enter(client)


def _state(client):
    return client.get(f"{URL}/estado").json()["state"]


def _call(client, path, body):
    return client.post(f"{URL}/{path}", json=body, headers=ORIGIN)


def _sell(client, *lines, method=CASH, tendered=None, request_id=None):
    """Cada linha: (livro, quantidade, preco em centimos)."""
    key = next(row["id"] for row in _state(client)["methods"] if row["name"] == method)
    return _call(client, "venda", {
        "request_id": request_id or str(uuid4()), "method": key, "tendered": tendered,
        "lines": [{"book": book, "quantity": quantity, "price": price} for book, quantity, price in lines],
    })


def _done(response):
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True
    return response.json()


def _refused(response, message, code=409):
    assert response.status_code == code, response.text
    assert message in response.json()["error"], response.json()["error"]
    return response.json()


def _pieces(cents):
    pieces = {}
    for value in cash_service.DENOMINATIONS:
        pieces[str(value)], cents = divmod(cents, value)
    return pieces


def _close(client, counted, notes="", expected=None):
    cash = _state(client)["cash"]
    return _call(client, "fechar", {
        "number": cash["number"], "expected": cash["expected"] if expected is None else expected,
        "pieces": _pieces(counted), "notes": notes,
    })


def _age(factory, days=1):
    with factory() as session:
        cash = session.scalars(select(BookstoreCashSession).where(BookstoreCashSession.status == "open")).one()
        cash.opened_at = datetime.now(timezone.utc) - timedelta(days=days)
        session.commit()


# ###################################################################################
# (1) PRONTO QUANDO: UM CULTO FECHA COM DIFERENCA ZERO
# ###################################################################################
def test_um_culto_fecha_com_diferenca_zero(seller, factory):
    assert _state(seller)["cash"] is None and _state(seller)["suggested_opening"] == 0
    _done(_call(seller, "abrir", {"amount": 5000}))
    sale = _done(_sell(seller, (1, 2, 789), (2, 1, 2000), tendered=5000))["sale"]
    assert sale == {"number": 1, "total": 3578, "books": 3, "method": CASH, "cash": True, "change": 1422}
    card = _done(_sell(seller, (1, 1, 789), method=CARD))["sale"]
    assert (card["number"], card["total"], card["cash"], card["change"]) == (2, 789, False, 0)
    _done(_sell(seller, (2, 1, 2000), method=MBWAY))
    _done(_call(seller, "movimento", {"kind": "reinforcement", "amount": 1000, "notes": "Trocos"}))
    _done(_call(seller, "movimento", {"kind": "handover", "amount": 3000, "notes": "Entregue ao tesoureiro"}))

    cash = _state(seller)["cash"]
    # 50,00 + 35,78 + 10,00 - 30,00. O troco, o cartao e o MB WAY nao entram.
    assert cash["expected"] == 6578 and cash["drawer_sales"] == 3578
    assert cash["other_methods"] == [{"name": CARD, "amount": 789}, {"name": MBWAY, "amount": 2000}]
    assert [row["kind"] for row in cash["movements"]] == ["handover", "reinforcement"]
    closed = _done(_close(seller, 6578))
    assert closed["closed"] == {"number": 1, "expected": 6578, "counted": 6578}
    assert closed["state"]["cash"] is None and closed["state"]["suggested_opening"] == 6578

    with factory() as session:
        assert stock_differences(session, IGREJA) == []
        assert set(session.execute(select(BookstoreProduct.number, BookstoreProduct.stock_quantity)
                                    .where(BookstoreProduct.entity_id == IGREJA))) == {(1, 7), (2, 1), (3, 0)}
        lines = session.scalars(select(BookstoreSaleLine).order_by(BookstoreSaleLine.id)).all()
        assert [(row.title, row.unit_cost) for row in lines][:2] == [("Livro A", 4), ("Livro B", 12)]
        row = session.scalars(select(BookstoreCashSession)).one()
        assert (row.status, row.closed_by_user_id, row.closed_by_name) == ("closed", VENDEDOR, f"Pessoa {VENDEDOR}")
        assert row.count_details == {key: value for key, value in _pieces(6578).items() if value}

    # O menu Caixa mostra o mesmo, e os movimentos do stock dizem de que venda vieram.
    _enter(seller, ADMIN)
    page = seller.get(CASH_URL, params={"editar": "1"}).text
    for text in ("Entregue ao tesoureiro", "Venda 1", "2 × Livro A, 1 × Livro B", "65,78 €", "7,89 €", "1 cêntimo"):
        assert text in page, text
    assert "Venda 1" in seller.get("/livraria/compras", params={"tab": "movimentos"}).text


# ###################################################################################
# (2) VENDA
# ###################################################################################
def test_repetir_o_pedido_devolve_a_mesma_venda(seller, factory):
    _done(_call(seller, "abrir", {"amount": 0}))
    key = str(uuid4())
    first = _done(_sell(seller, (1, 1, 789), tendered=1000, request_id=key))
    assert _done(_sell(seller, (1, 1, 789), tendered=1000, request_id=key))["sale"] == first["sale"]
    # Com outro conteudo nao e uma repeticao: dizer que correu bem perdia livros.
    for lines, options in (
        (((1, 2, 789),), {"tendered": 2000}), (((1, 1, 789), (2, 1, 2000)), {"tendered": 5000}),
        (((1, 1, 789),), {"method": CARD}), (((1, 1, 789),), {"tendered": 2000}),
    ):
        _refused(_sell(seller, *lines, request_id=key, **options), "já ficou registado na venda 1")
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(BookstoreSale)) == 1
    # A resposta perdeu-se e a caixa fechou: repetir continua a dizer que venda foi.
    _done(_close(seller, 789))
    assert _done(_sell(seller, (1, 1, 789), tendered=1000, request_id=key))["sale"]["number"] == 1


@pytest.mark.parametrize("lines,options,message", [
    (((1, 1, 700),), {"tendered": 5000}, "O preço de Livro A mudou"),
    (((1, 11, 789),), {"tendered": 9000}, "Livro A: só há 10 em stock"),
    (((3, 1, 500),), {"tendered": 5000}, "Livro inativo já não está à venda"),
    (((9, 1, 500),), {"tendered": 5000}, "Escolha os livros da lista"),
    (((1, 1, 789), (1, 1, 789)), {"tendered": 5000}, "aparece duas vezes"),
    (((1, 1, 789),), {"tendered": 700}, "não chega"),
    (((1, 1, 789),), {}, "não chega"),
])
def test_venda_recusada_nao_grava_nada(seller, factory, lines, options, message):
    _done(_call(seller, "abrir", {"amount": 1000}))
    answer = _refused(_sell(seller, *lines, **options), message)
    # O ecra recebe os precos e o stock atuais, para se corrigir.
    assert {row["number"]: row["price"] for row in answer["state"]["books"]} == {1: 789, 2: 2000}
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(BookstoreSale)) == 0
        assert stock_differences(session, IGREJA) == []


def test_pedidos_mal_formados(seller):
    _done(_call(seller, "abrir", {"amount": 0}))
    good = {"request_id": str(uuid4()), "method": 1, "lines": [{"book": 1, "quantity": 1, "price": 789}]}
    for change in (
        {"request_id": "abc"}, {"lines": []}, {"lines": [{"book": 1, "quantity": 0, "price": 789}]},
        {"lines": [{"book": 1, "quantity": 1.5, "price": 789}]}, {"lines": [{"book": 1, "quantity": 1, "price": 7.89}]},
        {"tendered": -1},
    ):
        assert _call(seller, "venda", {**good, **change}).status_code == 422
    _refused(_call(seller, "venda", {**good, "method": 999}), "Escolha outra forma de pagamento")


def test_vender_sem_stock_so_com_a_definicao(seller, factory):
    with factory() as session:
        session.add(BookstoreSettings(entity_id=IGREJA, allow_sale_without_stock=True))
        session.commit()
    _done(_call(seller, "abrir", {"amount": 0}))
    _done(_sell(seller, (2, 4, 2000), method=CARD))
    with factory() as session:
        assert stock_differences(session, IGREJA) == []


# ###################################################################################
# (3) CAIXA
# ###################################################################################
def test_uma_caixa_aberta_por_entidade(seller):
    _refused(_sell(seller, (1, 1, 789), tendered=1000), "A caixa está fechada")
    _refused(_call(seller, "movimento", {"kind": "handover", "amount": 100, "notes": "x"}), "A caixa está fechada")
    _done(_call(seller, "abrir", {"amount": 1000}))
    _refused(_call(seller, "abrir", {"amount": 1000}), f"já está aberta, por Pessoa {VENDEDOR}")


def test_reforco_e_retirada(seller, factory):
    _done(_call(seller, "abrir", {"amount": 1000}))
    for body, message in (
        ({"kind": "handover", "amount": 500, "notes": "  "}, "Indique o motivo"),
        ({"kind": "handover", "amount": 0, "notes": "x"}, "valor válido"),
        ({"kind": "handover", "amount": 1001, "notes": "x"}, "Não há esse dinheiro"),
        ({"kind": "refund", "amount": 100, "notes": "x"}, "Escolha reforço ou retirada"),
    ):
        _refused(_call(seller, "movimento", body), message)
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(BookstoreCashMovement)) == 0


def test_diferenca_so_fecha_com_nota(seller, factory):
    _done(_call(seller, "abrir", {"amount": 1000}))
    _refused(_close(seller, 900), "Há uma diferença")
    _refused(_close(seller, 1000, expected=900), "enquanto contava")
    bad = {"number": 1, "expected": 1000, "pieces": {"300": 1}, "notes": ""}
    _refused(_call(seller, "fechar", bad), "não existe")
    _done(_close(seller, 900, "Faltou 1 €"))
    _refused(_call(seller, "fechar", {**bad, "pieces": {}}), "A caixa está fechada")
    _enter(seller, ADMIN)
    page = seller.get(CASH_URL, params={"editar": "1"}).text
    assert "−1,00 €" in page and "Faltou 1 €" in page and "is-wrong" in page


def test_caixa_de_outro_dia_fecha_se_antes_de_vender(seller, factory):
    _done(_call(seller, "abrir", {"amount": 1000}))
    assert _state(seller)["cash"]["stale"] is False
    _age(factory)
    assert _state(seller)["cash"]["stale"] is True
    _refused(_sell(seller, (1, 1, 789), tendered=1000), "aberta de outro dia")
    _done(_close(seller, 1000))
    _done(_call(seller, "abrir", {"amount": 1000}))
    assert _done(_sell(seller, (1, 1, 789), tendered=1000))["sale"]["number"] == 1
    assert _state(seller)["cash"]["number"] == 2


def test_o_dia_da_caixa_acaba_as_cinco():
    day = cash_service.cash_day
    # Em janeiro, Lisboa esta em UTC.
    assert day(datetime(2026, 1, 10, 22, tzinfo=timezone.utc)) == day(datetime(2026, 1, 11, 4, 59, tzinfo=timezone.utc))
    assert day(datetime(2026, 1, 11, 5, tzinfo=timezone.utc)) != day(datetime(2026, 1, 11, 4, 59, tzinfo=timezone.utc))


# ###################################################################################
# (4) FORMAS DE PAGAMENTO
# ###################################################################################
def _save(client, key="", **data):
    params = {"tab": "formas", **({"editar": key} if key else {})}
    return client.post(CASH_URL, params=params, data=data, headers=ORIGIN)


def test_formas_de_pagamento_mudam_se_no_menu_caixa(seller, factory):
    assert [row["name"] for row in _state(seller)["methods"]] == [CASH, CARD, MBWAY]
    _done(_call(seller, "abrir", {"amount": 0}))
    _done(_sell(seller, (1, 1, 789), method=CARD))
    _enter(seller, ADMIN)
    with factory() as session:
        keys = {row.name: str(row.id) for row in session.scalars(select(BookstorePaymentMethod))}
    assert _save(seller, keys[CARD], nome="Multibanco", ordem="0", dinheiro="nao", estado="ativo").status_code == 303
    assert _save(seller, keys[MBWAY], nome=MBWAY, ordem="3", dinheiro="nao", estado="inativo").status_code == 303
    assert _save(seller, nome="Vale", ordem="", dinheiro="nao", estado="ativo").status_code == 303
    assert "já existe" in _save(seller, nome="multibanco", ordem="1").text
    assert "Indique o nome" in _save(seller, nome=" ", ordem="1").text
    assert "número inteiro" in _save(seller, nome="Outra", ordem="-1").text
    assert [row["name"] for row in _state(seller)["methods"]] == ["Multibanco", "Vale", CASH]
    # O que ja foi vendido guarda o nome desse dia.
    assert _state(seller)["cash"]["other_methods"] == [{"name": CARD, "amount": 789}]

    assert "error=" in _save(seller, keys[CASH], operacao="eliminar").headers["location"]
    assert "success=" in _save(seller, keys[MBWAY], operacao="eliminar").headers["location"]
    _save(seller, keys[CARD], nome="Multibanco", ordem="0", dinheiro="nao", estado="inativo")
    assert "vendas+com+esta+forma" in _save(seller, keys[CARD], operacao="eliminar").headers["location"]
    page = seller.get(CASH_URL, params={"tab": "formas", "editar": keys[CASH]}).text
    assert 'value="Dinheiro"' in page and "Multibanco" in page
    assert seller.get(CASH_URL, params={"tab": "formas", "editar": "999"}).status_code == 404


# ###################################################################################
# (5) ACESSO
# ###################################################################################
def test_so_exibir_ve_mas_nao_vende(seller, monkeypatch):
    _done(_call(seller, "abrir", {"amount": 0}))
    monkeypatch.setattr(access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda self, s, context=None: [
        {"key": "p_pos", "status": "ativo", "menu_origin": "livraria_pos", "authorization_level": "v2:exibir"}])
    assert _state(seller)["can_sell"] is False
    for response in (
        _sell(seller, (1, 1, 789), tendered=1000), _call(seller, "abrir", {"amount": 0}),
        _call(seller, "movimento", {"kind": "reinforcement", "amount": 1, "notes": "x"}), _close(seller, 0),
    ):
        _refused(response, "Não tem permissão", 403)


def test_sem_acesso_e_sem_sessao_respondem_em_json(seller):
    _enter(seller, SEM_PERFIL)
    _refused(seller.get(f"{URL}/estado"), "Não tem acesso", 403)
    _refused(_call(seller, "abrir", {"amount": 0}), "Não tem acesso", 403)
    seller.cookies.clear()
    _refused(seller.get(f"{URL}/estado"), "A sessão terminou", 401)
    _refused(_call(seller, "abrir", {"amount": 0}), "A sessão terminou", 401)


def test_outra_entidade_nao_aparece(seller, factory):
    with factory() as session:
        session.add(BookstoreCashSession(
            entity_id=OUTRA, number=7, opening_amount=99, opened_by_user_id=ADMIN, opened_by_name="Outra pessoa"))
        session.commit()
    page = seller.get(URL).text
    data = json.loads(re.search(r'<script id="pos-data"[^>]*>(.*?)</script>', page, re.S).group(1))
    assert [row["title"] for row in data["state"]["books"]] == ["Livro A", "Livro B"]
    assert data["state"]["cash"] is None and "Segredo" not in page and "Outra pessoa" not in page
    _enter(seller, ADMIN)
    assert "Outra pessoa" not in seller.get(CASH_URL).text
    assert seller.get(CASH_URL, params={"editar": "7"}).status_code == 404
