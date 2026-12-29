"""Livraria, etapa 6B: vender a credito, receber a divida e imprimir o comprovativo. docs/specs/livraria-pos-v1.md"""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from appgenesis.models import BookstoreCashSession, BookstorePaymentMethod, BookstoreSale, EntityMember
from appgenesis.modules.bookstore import cash as cash_service
from appgenesis.modules.bookstore.payment_methods import ensure_methods
from appgenesis.services.support_account import SUPPORT_ACCOUNT_DOMAIN

from test_livraria_base_v1 import ADMIN, IGREJA, OUTRA, VENDEDOR, client, factory  # noqa: F401
from test_livraria_pos_v1 import (  # noqa: F401 - manager e seller sao fixtures
    CARD, CASH, CASH_URL, MBWAY, ORIGIN, URL, _age, _call, _close, _done, _enter, _only, _pay, _refused, _save, _sell,
    _state, _stock, _void, manager, seller,
)

ANA, RUI, APAGADA, SUPORTE = 901, 902, 903, 904
LINE = (2, 1, 2000)


@pytest.fixture(autouse=True)
def people(seller, factory):
    with factory() as session:
        session.add_all([
            EntityMember(entity_id=IGREJA, id=ANA, full_name="Ana Conceição", primary_phone="+351 910 000 111"),
            EntityMember(entity_id=IGREJA, id=RUI, full_name="Rui Teste"),
            EntityMember(entity_id=IGREJA, id=APAGADA, full_name="Ana Apagada", deleted_at=cash_service.datetime.now()),
            EntityMember(entity_id=IGREJA, id=SUPORTE, full_name="Ana Suporte", email=f"x@{SUPPORT_ACCOUNT_DOMAIN}"),
            EntityMember(entity_id=OUTRA, id=ANA, full_name="Ana de Outra"),
            EntityMember(entity_id=OUTRA, id=905, full_name="Ana Segredo"),
        ])
        session.commit()


def _credit(client, *lines, paid=(), customer=None, request_id=None):
    """Vende a credito o que sobra de paid."""
    lines = lines or (LINE,)
    left = sum(row[1] * row[2] for row in lines) - sum(amount for _, amount, _ in paid)
    payments = [{"method": _state(client)["credit"]["id"], "amount": left}, *_pay(client, *paid)]
    return _call(client, "venda", {
        "request_id": request_id or str(uuid4()), "payments": payments,
        "lines": [dict(zip(("book", "quantity", "price"), row)) for row in lines],
        "customer": customer if customer is not None else {"member": ANA},
    })


def _receive(client, number, due, amount=None, method=CASH, tendered=None):
    amount = due if amount is None else amount
    [payment] = _pay(client, (method, amount, (tendered or amount) if method == CASH else None))
    return _call(client, "receber", {"number": number, "due": due, "payment": payment})


def _search(client, text):
    return _done(_call(client, "clientes", {"text": text}))["customers"]


def _debts(client):
    return [(row["number"], row["customer"], row["due"], row["customer_due"])
            for row in client.get(f"{URL}/dividas").json()["debts"]]


def _check_sums(factory):
    """O que se recebeu explica sempre o que se vendeu."""
    with factory() as session:
        rows = cash_service.list_cash(session, IGREJA)
        totals = cash_service.cash_totals(session, IGREJA, rows)
        for row in totals.values():
            received = sum(amount for _, amount, _ in row.methods) - sum(amount for _, amount, _ in row.refunds)
            assert received == row.sales_total - (row.credit - row.credit_cancelled) + row.debts_total
        return {cash.number: totals[cash.id] for cash in rows}


# ###################################################################################
# (1) VENDER A CREDITO
# ###################################################################################
def test_vender_a_credito_e_receber_noutra_caixa(seller, factory):
    _done(_call(seller, "abrir", {"amount": 1000}))
    key = str(uuid4())
    sale = _done(_credit(seller, paid=((CASH, 500, 1000),), request_id=key))["sale"]
    assert (sale["total"], sale["due"], sale["customer"]) == (2000, 1500, "Ana Conceição")
    # O credito fica no fim, mesmo quando vem primeiro no pedido.
    assert [(row["name"], row["credit"], row["change"]) for row in sale["payments"]] == [
        (CASH, False, 500), ("Crédito", True, 0)]
    cash = _state(seller)["cash"]
    assert (cash["expected"], cash["drawer_sales"], cash["credit"], cash["drawer_debts"]) == (1500, 500, 1500, 0)
    assert cash["other_methods"] == []
    assert _debts(seller) == [(1, "Ana Conceição", 1500, 1500)]
    _done(_close(seller, 1500))
    before = _check_sums(factory)[1]

    _refused(_receive(seller, 1, 1500), "A caixa está fechada")
    _done(_call(seller, "abrir", {"amount": 0}))
    paid = _done(_receive(seller, 1, 1500, 600, tendered=1000))["sale"]
    assert paid["due"] == 900 and paid["payments"][-1]["change"] == 400 and paid["payments"][-1]["at"]
    # O mesmo pedido outra vez: a divida que o ecra via ja nao e a mesma.
    _refused(_receive(seller, 1, 1500, 600), "A dívida da venda VS00000001 mudou")
    _refused(_receive(seller, 1, 900, 901), "não pode passar da dívida")
    _refused(_receive(seller, 1, 900, 0), "não pode passar da dívida")
    _refused(_receive(seller, 1, 900, tendered=899), "não chega")
    _done(_receive(seller, 1, 900, method=CARD))
    _refused(_receive(seller, 1, 900), "já está paga")
    assert _debts(seller) == []
    # Repetir a venda depois de receber a divida, na mesma forma de pagamento, continua a ser a mesma venda.
    assert _done(_credit(seller, paid=((CASH, 500, 1000),), request_id=key))["sale"]["number"] == 1

    cash = _state(seller)["cash"]
    assert (cash["expected"], cash["drawer_sales"], cash["drawer_debts"], cash["sales"]) == (600, 0, 600, 0)
    assert cash["other_methods"] == [{"name": CARD, "amount": 900}]
    totals = _check_sums(factory)
    assert totals[1] == before and (totals[2].debts_total, totals[2].sales_total) == (15, 0)
    _done(_close(seller, 600))
    _enter(seller, ADMIN)
    page = seller.get(CASH_URL, params={"editar": "2"}).text
    for text in ("Dívidas recebidas em dinheiro", "6,00 €", "15,00 €", "VS00000001"):
        assert text in page, text
    page = seller.get(CASH_URL, params={"editar": "1"}).text
    assert "Vendido a crédito" in page and "Cliente: Ana Conceição" in page and "falta pagar" not in page


@pytest.mark.parametrize("customer,message", [
    ({}, "precisa de um cliente"), ({"name": "Zé"}, "precisa de um cliente"),
    ({"name": "Zé", "phone": "12345"}, "precisa de um cliente"), ({"phone": "912345678"}, "precisa de um cliente"),
    ({"member": 905}, "já não está nos Contactos"), ({"member": APAGADA}, "já não está nos Contactos"),
    ({"member": SUPORTE}, "já não está nos Contactos"), ({"name": "Z" * 151, "phone": "912345678"}, "no máximo 150"),
])
def test_credito_exige_um_cliente_da_entidade(seller, factory, customer, message):
    _done(_call(seller, "abrir", {"amount": 0}))
    _refused(_credit(seller, customer=customer), message)
    with factory() as session:
        assert session.scalars(select(BookstoreSale)).all() == []


def test_venda_paga_nao_guarda_cliente(seller):
    _done(_call(seller, "abrir", {"amount": 0}))
    body = {"request_id": str(uuid4()), "lines": [{"book": 2, "quantity": 1, "price": 2000}],
            "payments": _pay(seller, (CARD, 2000, None)), "customer": {"member": ANA}}
    _refused(_call(seller, "venda", body), "Só uma venda a crédito")


def test_repetir_com_outro_cliente_e_recusado(seller, factory):
    _done(_call(seller, "abrir", {"amount": 0}))
    key, other = str(uuid4()), {"name": " Zé  Silva ", "phone": "912 345 678"}
    first = _done(_credit(seller, customer=other, request_id=key))["sale"]
    assert _done(_credit(seller, customer=other, request_id=key))["sale"] == first
    for customer in ({"member": ANA}, {**other, "phone": "912345679"}, {**other, "name": "Zé"}):
        _refused(_credit(seller, customer=customer, request_id=key), "já ficou registado na venda VS00000001")
    _done(_credit(seller))
    with factory() as session:
        rows = session.execute(select(
            BookstoreSale.customer_member_id, BookstoreSale.customer_name, BookstoreSale.customer_phone
        ).order_by(BookstoreSale.number)).all()
    # Os dados da pessoa dos Contactos nao sao copiados.
    assert [tuple(row) for row in rows] == [(None, "Zé Silva", "912 345 678"), (ANA, None, None)]


# ###################################################################################
# (2) CLIENTES E DIVIDAS
# ###################################################################################
def test_procurar_clientes_e_ver_o_que_devem(seller, factory):
    _done(_call(seller, "abrir", {"amount": 0}))
    assert _search(seller, "conceicao an") == [{"entity": IGREJA, "member": ANA, "place": "Contactos", "name": "Ana Conceição", "phone": "…111", "due": 0}]
    # So a Ana da entidade: nem a apagada, nem a conta de suporte, nem as de outra entidade.
    assert [row["name"] for row in _search(seller, "ana")] == ["Ana Conceição"]
    assert _search(seller, "a") == [] and _search(seller, " ") == []
    _done(_credit(seller))
    _done(_credit(seller, (1, 1, 789)))
    _done(_credit(seller, (1, 1, 789), customer={"name": "Zé Silva", "phone": "+351 912 345 678"}))
    _done(_credit(seller, (1, 1, 789), customer={"name": "José Silva", "phone": "912345678"}))
    assert _search(seller, "ana")[0]["due"] == 2789
    # O mesmo telefone e a mesma pessoa, mesmo com outro nome.
    assert [(row["member"], row["due"]) for row in _search(seller, "912 345 678")] == [(None, 1578)] * 2
    # Pelo telefone, a pessoa dos Contactos vem com o que deve: o ecra avisa antes de a tratar como outra.
    assert _search(seller, "910000111") == [{"entity": IGREJA, "member": ANA, "place": "Contactos", "name": "Ana Conceição", "phone": "…111", "due": 2789}]
    assert _debts(seller) == [
        (1, "Ana Conceição", 2000, 2789), (2, "Ana Conceição", 789, 2789), (4, "José Silva", 789, 1578),
        (3, "Zé Silva", 789, 1578)]
    with factory() as session:
        session.get(EntityMember, (IGREJA, ANA)).deleted_at = cash_service.datetime.now()
        session.commit()
    # Quem saiu dos Contactos continua a dever.
    assert _debts(seller)[0] == (1, "Ana Conceição", 2000, 2789)
    _done(_receive(seller, 1, 2000))
    assert _debts(seller)[0] == (2, "Ana Conceição", 789, 789)


def test_a_divida_antiga_nao_se_perde_atras_de_vendas_novas(seller, factory, monkeypatch):
    monkeypatch.setattr("appgenesis.modules.bookstore.sales.RECENT_SALES", 1)
    _done(_call(seller, "abrir", {"amount": 0}))
    _done(_credit(seller))
    _done(_sell(seller, (1, 1, 789), method=CARD))
    assert [row["number"] for row in seller.get(f"{URL}/vendas").json()["sales"]] == [2]
    assert [row[0] for row in _debts(seller)] == [1]


def test_o_estado_nao_traz_pessoas_nem_dividas(seller):
    _done(_call(seller, "abrir", {"amount": 0}))
    _done(_credit(seller))
    for text in (seller.get(f"{URL}/estado").text, seller.get(URL).text):
        assert "Conceição" not in text and "Concei\\u00e7" not in text


def test_divida_de_outra_entidade_nao_existe(seller, factory):
    _done(_call(seller, "abrir", {"amount": 0}))
    with factory() as session:
        cash = BookstoreCashSession(
            entity_id=OUTRA, number=1, opening_amount=0, opened_by_user_id=ADMIN, opened_by_name="Outra")
        session.add(cash)
        session.flush()
        session.add(BookstoreSale(
            entity_id=OUTRA, number=7, client_request_id=str(uuid4()), cash_session_id=cash.id, seller_user_id=ADMIN,
            seller_name="Outra", subtotal=5, total=5, customer_name="Ana Vizinha", customer_phone="912345678"))
        session.commit()
    _refused(_receive(seller, 7, 500), "não existe")
    assert _debts(seller) == [] and "Ana Vizinha" not in str(_search(seller, "ana"))


def test_caixa_de_outro_dia_nao_recebe(seller, factory):
    _done(_call(seller, "abrir", {"amount": 0}))
    _done(_credit(seller))
    _age(factory)
    _refused(_receive(seller, 1, 2000), "aberta de outro dia")


def test_so_quem_vende_procura_clientes_e_recebe(seller, monkeypatch):
    _done(_call(seller, "abrir", {"amount": 0}))
    _done(_credit(seller))
    payment = _pay(seller, (CARD, 2000, None))[0]
    for level in ("exibir", "exibir,eliminar"):
        _only(monkeypatch, level)
        for response in (
            _call(seller, "clientes", {"text": "ana"}), seller.get(f"{URL}/dividas"),
            _call(seller, "receber", {"number": 1, "due": 2000, "payment": payment}),
        ):
            _refused(response, "Não tem permissão", 403)


# ###################################################################################
# (3) ANULAR UMA VENDA A CREDITO
# ###################################################################################
def test_anular_devolve_so_o_que_foi_pago(manager, factory):
    _done(_call(manager, "abrir", {"amount": 0}))
    _done(_credit(manager, paid=((CASH, 500, 500),)))
    _done(_close(manager, 500))
    before = _check_sums(factory)[1]
    _done(_call(manager, "abrir", {"amount": 500}))
    _done(_receive(manager, 1, 1500, 300))
    _done(_receive(manager, 1, 1200, 200, method=MBWAY))
    _refused(_void(manager, 1), "Devolva primeiro")
    sale = _done(_void(manager, 1, returned=True))["sale"]
    assert sale["due"] == 0 and _debts(manager) == []
    _refused(_receive(manager, 1, 1000), "foi anulada")
    cash = _state(manager)["cash"]
    # 5,00 de abertura + 3,00 da divida - 8,00 devolvidos em dinheiro, das duas caixas.
    assert (cash["expected"], cash["refund"]) == (0, 800)
    assert cash["other_refunds"] == [{"name": MBWAY, "amount": 200}]
    totals = _check_sums(factory)
    assert totals[1] == before and totals[2].credit_cancelled == 10
    assert _stock(factory) == {1: 10, 2: 3, 3: 0}


def test_anular_credito_sem_nada_pago(manager, factory):
    _done(_call(manager, "abrir", {"amount": 0}))
    _done(_credit(manager))
    # Nada a devolver: nem confirmacao, nem dinheiro na gaveta.
    _done(_void(manager, 1))
    assert _state(manager)["cash"]["refund"] == 0 and _check_sums(factory)[1].sales_total == 0


# ###################################################################################
# (4) FORMA DE PAGAMENTO E DEFINICOES
# ###################################################################################
def test_o_credito_junta_se_a_quem_ja_tem_formas_de_pagamento(seller, factory):
    with factory() as session:
        session.add(BookstorePaymentMethod(entity_id=OUTRA, name="crédito", display_order=4))
        session.commit()
        assert ensure_methods(session, OUTRA) and not ensure_methods(session, OUTRA)
        rows = session.scalars(select(BookstorePaymentMethod).where(BookstorePaymentMethod.entity_id == OUTRA)).all()
        assert [(row.name, row.is_credit, row.display_order) for row in rows] == [
            ("crédito", False, 4), ("Pagar depois", True, 5)]


def test_mudar_e_desligar_o_credito(seller, factory):
    _done(_call(seller, "abrir", {"amount": 0}))
    _done(_credit(seller))
    key = str(_state(seller)["credit"]["id"])
    _enter(seller, ADMIN)
    page = seller.get(CASH_URL, params={"tab": "formas", "editar": key}).text
    form = page[page.index('id="livraria-editar"'):page.index('id="livraria-formas-ativas"')]
    assert 'value="Crédito"' in form and "vendas a crédito" in form and 'name="dinheiro"' not in form
    # Nem com um pedido feito a mao o credito entra na gaveta.
    assert _save(seller, key, nome="Fiado", ordem="9", dinheiro="sim", estado="ativo").status_code == 303
    assert _state(seller)["credit"]["name"] == "Fiado"
    with factory() as session:
        row = session.get(BookstorePaymentMethod, int(key))
        assert (row.is_credit, row.gives_change, row.goes_to_drawer) == (True, False, False)
    _save(seller, key, nome="Fiado", ordem="9", estado="inativo")
    assert "error=" in _save(seller, key, operacao="eliminar").headers["location"]
    _enter(seller)
    assert _state(seller)["credit"] is None
    payments = [{"method": int(key), "amount": 2000}]
    body = {"request_id": str(uuid4()), "lines": [{"book": 2, "quantity": 1, "price": 2000}], "payments": payments,
            "customer": {"member": ANA}}
    _refused(_call(seller, "venda", body), "Escolha outra forma de pagamento")
    # O que ja se deve continua a receber-se.
    _done(_receive(seller, 1, 2000))


def test_divida_nao_se_paga_a_credito(seller):
    _done(_call(seller, "abrir", {"amount": 0}))
    _done(_credit(seller))
    payment = {"method": _state(seller)["credit"]["id"], "amount": 2000}
    _refused(_call(seller, "receber", {"number": 1, "due": 2000, "payment": payment}), "não se paga a crédito")


def test_textos_do_comprovativo(seller):
    assert _state(seller)["receipt"]["header"] == "" and _state(seller)["receipt"]["entity"]
    _enter(seller, ADMIN)
    save = lambda **data: seller.post(f"{CASH_URL}/definicoes", data=data, headers=ORIGIN)  # noqa: E731
    assert "success=" in save(limite="10", cabecalho=" Rua  Um\r\nBraga ", rodape="<b>Obrigado</b>").headers["location"]
    page = seller.get(CASH_URL, params={"tab": "definicoes"}).text
    assert ">Rua Um\nBraga</textarea>" in page and "&lt;b&gt;Obrigado" in page and "<b>Obrigado" not in page
    answer = save(limite="x", cabecalho="Escrito agora", rodape="")
    assert answer.status_code == 422 and ">Escrito agora</textarea>" in answer.text
    assert "no máximo 300" in save(limite="10", cabecalho="", rodape="a" * 301).text
    _enter(seller)
    receipt = _state(seller)["receipt"]
    assert (receipt["header"], receipt["footer"]) == ("Rua Um\nBraga", "<b>Obrigado</b>")


def test_o_comprovativo_tem_o_preco_de_cada_livro(seller):
    _done(_call(seller, "abrir", {"amount": 0}))
    sale = _done(_sell(seller, (1, 2, 789, 1000), tendered=2000))["sale"]
    assert [(row["quantity"], row["price"], row["discount"], row["total"]) for row in sale["lines"]] == [
        (2, 789, 158, 1420)]
    assert Decimal(sale["total"]) == 1420 and sale["customer"] == "" and sale["due"] == 0
    assert VENDEDOR and sale["by"] == f"Pessoa {VENDEDOR}"
