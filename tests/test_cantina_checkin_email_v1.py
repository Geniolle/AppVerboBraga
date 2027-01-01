"""Cantina: check-in de quem compra, entidades que compram e comprovativo por email. docs/specs/cantina-pos-v1.md"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from appgenesis.models import (
    BookstoreBuyerEntity, BookstoreCheckin, CanteenBuyerEntity, CanteenSale, CanteenSettings, EntityMember,
)
from appgenesis.modules.bookstore import buyers, points, receipts
from appgenesis.modules.bookstore.buyers import Buyer
from appgenesis.modules.bookstore.customers import search_customers
from appgenesis.modules.bookstore.settings import save_points
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.modules.canteen.settings import save_settings
from appgenesis.routes.bookstore import checkin as checkin_page
from appgenesis.services import mobile_bookstore

from test_cantina_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, DE_OUTRA, FUNCTIONS, IGREJA, OUTRA, OWNER, SEM_EXIBIR, SEM_PERFIL, VENDEDOR, _person, client, enter, factory,
    setup_canteen,
)
from test_cantina_pos_v1 import (  # noqa: F401 - seller e fixture
    CARD, COFFEE, ORIGIN, URL, _call, _done, _refused, _sell, _settings, _state, seller,
)
from test_livraria_base_v1 import setup_bookstore

ANA, RUI = SEM_PERFIL, SEM_EXIBIR
DONO = 6
CASH_URL = "/cantina/caixa"


@pytest.fixture()
def outbox(monkeypatch):
    """O servidor de email de teste: guarda as mensagens em vez de as enviar."""
    sent = []

    class Server:
        def __init__(self, *_, **__):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(receipts, "app_settings", SimpleNamespace(
        SMTP_HOST="smtp.test", SMTP_PORT=25, SMTP_USE_TLS=False, SMTP_USERNAME="", SMTP_PASSWORD="",
        SMTP_FROM_EMAIL="loja@exemplo.test"))
    monkeypatch.setattr(receipts.smtplib, "SMTP", Server)
    return sent


def _qr(factory, entity_id=IGREJA, shop=points.CANTEEN):
    with factory() as session:
        row, token = points.create_checkin(session, entity_id, Actor(VENDEDOR, "Teste"), shop)
        session.commit()
        return row.id, token


def _claim(factory, token, user=ANA, entity_id=IGREJA):
    with factory() as session:
        buyer = points.claim_checkin(session, entity_id, user, token)
        session.commit()
        return buyer


def _arrive(factory, user=ANA):
    checkin, token = _qr(factory)
    _claim(factory, token, user)
    return checkin


def _sale(client, checkin=None, credit=False, request_id=None, **extra):
    state = _state(client)
    method = state["credit"]["id"] if credit else {row["name"]: row["id"] for row in state["methods"]}[CARD]
    body = {
        "request_id": request_id or str(uuid4()), "lines": [{"product": COFFEE, "quantity": 2, "price": 50}],
        "payments": [{"method": method, "amount": 100, "tendered": None}], **extra}
    return _call(client, "venda", body if checkin is None else {**body, "checkin": checkin})


def _bookstore(factory, entity_id=IGREJA, number=1001):
    with factory() as session:
        setup_bookstore.install(session)
        setup_bookstore.activate(session, number)
        save_points(session, entity_id, True, "1", "40", "5", "10", "30")
        session.commit()


# ###################################################################################
# (1) CHECK-IN
# ###################################################################################
def test_o_qr_identifica_sem_pontos_e_nao_depende_da_livraria(seller, factory):
    answer = _done(_call(seller, "checkin", {}))
    checkin = answer["checkin"]
    assert checkin["image"].startswith("data:image/svg+xml") and "state" not in answer
    status = lambda number: _done(seller.get(f"{URL}/checkin", params={"numero": number}))  # noqa: E731
    assert status(checkin["id"])["stage"] == "waiting"
    number, token = _qr(factory)
    assert _claim(factory, token) == Buyer(IGREJA, ANA)
    assert status(number)["guest"] == {"id": number, "name": f"Pessoa {ANA}", "due": 0}
    sale = _done(_sale(seller, number))["sale"]
    assert (sale["customer"], sale["person"], sale["due"]) == (f"Pessoa {ANA}", True, 0)
    with factory() as session:
        row = session.scalars(select(CanteenSale)).one()
        assert (row.customer_entity_id, row.customer_member_id, row.checkin_id) == (IGREJA, ANA, number)


def test_sem_check_in_vende_se_na_mesma(seller):
    sale = _done(_sale(seller))["sale"]
    assert (sale["customer"], sale["person"]) == ("", False)
    _refused(_sale(seller, customer={"member": ANA}), "Só uma venda a crédito")


def test_um_check_in_serve_uma_venda_e_repetir_nao_vende_outra_vez(seller, factory):
    checkin, token = _qr(factory)
    _refused(_sale(seller, checkin), "já não serve")  # por confirmar
    _claim(factory, token)
    request_id = str(uuid4())
    first = _done(_sale(seller, checkin, request_id=request_id))["sale"]
    assert _done(_sale(seller, checkin, request_id=request_id))["sale"] == first
    _refused(_sale(seller, request_id=request_id), "com outros valores")
    _refused(_sale(seller, checkin), "já não serve")
    _refused(_sale(seller, _arrive(factory), customer={"member": RUI}), "quem o fez")


def test_a_credito_a_divida_fica_em_quem_fez_check_in(seller, factory):
    sale = _done(_sale(seller, _arrive(factory), credit=True))["sale"]
    assert (sale["customer"], sale["due"]) == (f"Pessoa {ANA}", 100)
    again = _arrive(factory)
    guest = _done(seller.get(f"{URL}/checkin", params={"numero": again}))["guest"]
    assert guest["due"] == 100


def test_uma_oferta_nao_leva_check_in(seller, factory):
    body = {"request_id": str(uuid4()), "lines": [{"product": COFFEE, "quantity": 1, "price": 50}], "payments": [],
            "gift": "Visita", "checkin": _arrive(factory)}
    _refused(_call(seller, "venda", body), "nem cliente")


def test_os_codigos_das_duas_lojas_nao_se_misturam(seller, factory):
    _bookstore(factory)
    used, other = _arrive(factory), _qr(factory, shop=points.BOOKSTORE)
    _claim(factory, other[1], RUI)
    _done(_sale(seller, used))
    _refused(_sale(seller, other[0]), "já não serve")
    assert _done(seller.get(f"{URL}/checkin", params={"numero": other[0]}))["stage"] == "expired"
    spare = _arrive(factory)
    with factory() as session:
        with pytest.raises(points.CatalogError, match="já não serve"):
            points.use_checkin(session, IGREJA, spare)
        for row in session.scalars(select(BookstoreCheckin)):
            row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        session.commit()
    # A limpeza da Livraria nao toca nos da Cantina; a da Cantina deixa os que tem venda.
    _qr(factory, shop=points.BOOKSTORE)
    with factory() as session:
        assert {used, spare} <= set(session.scalars(select(BookstoreCheckin.id)))
    _qr(factory)
    with factory() as session:
        left = set(session.scalars(select(BookstoreCheckin.id)))
        assert used in left and spare not in left


def test_desligado_nas_definicoes(seller, factory):
    assert _state(seller)["checkin"] is True
    checkin, (_, waiting) = _arrive(factory), _qr(factory)
    _settings(factory, checkin_enabled=False)
    assert _state(seller)["checkin"] is False
    _refused(_call(seller, "checkin", {}), "em Definições")
    _refused(_sale(seller, checkin), "desligado")
    with pytest.raises(points.CatalogError, match="desligado em Igreja"):
        _claim(factory, waiting, RUI)


def test_a_pagina_e_a_app_dizem_a_loja_e_nao_falam_de_pontos(seller, factory, monkeypatch):
    monkeypatch.setattr(checkin_page, "SessionLocal", factory)
    _settings(factory, store_name="Café da Praça")
    _bookstore(factory)
    (_, token), (_, other) = _qr(factory), _qr(factory)
    page, buyer = f"/livraria/checkin/{token}", TestClient(seller.app, follow_redirects=False)
    texts = [buyer.get(page).text]
    enter(buyer, ANA)
    texts += [buyer.get(page).text, buyer.post(page, headers=ORIGIN).text]
    assert all("Café da Praça" in text and "pontos" not in text and "voucher" not in text for text in texts)
    assert "Fazer check-in" in texts[1] and "Check-in feito" in texts[2]
    with factory() as session:
        actor = SimpleNamespace(entity_id=IGREJA, entity_user_id=RUI)
        assert mobile_bookstore.check_in(session, actor, other) == {"message": "Check-in feito em Café da Praça."}


# ###################################################################################
# (2) ENTIDADES QUE COMPRAM
# ###################################################################################
def test_a_cantina_tem_a_sua_lista_de_entidades(seller, factory):
    _bookstore(factory)  # a Igreja tem a sua livraria e pode comprar na Cantina da Owner na mesma
    with factory() as session:
        setup_canteen.activate(session, 1000)
        session.commit()
    (_, token) = _qr(factory, OWNER)
    with pytest.raises(points.CatalogError, match="não compra nesta loja"):
        _claim(factory, token)
    with factory() as session:
        buyers.save_served_entities(session, OWNER, ["1001", "1002"], CanteenBuyerEntity)
        session.commit()
        assert buyers.served_entities(session, OWNER, CanteenBuyerEntity) == [IGREJA, OUTRA]
        assert session.scalars(select(BookstoreBuyerEntity)).all() == []
        found = search_customers(session, OWNER, f"Pessoa {ANA}", CanteenSale, CanteenBuyerEntity)
        assert [row.buyer for row in found] == [Buyer(IGREJA, ANA)]
        assert search_customers(session, OWNER, f"Pessoa {ANA}", CanteenSale) == []
    assert _claim(factory, token) == Buyer(IGREJA, ANA)
    assert _claim(factory, _qr(factory, OWNER)[1], DE_OUTRA, OUTRA) == Buyer(OUTRA, DE_OUTRA)
    with factory() as session:
        buyers.save_served_entities(session, OWNER, ["1002"], CanteenBuyerEntity)
        assert buyers.served_entities(session, OWNER, CanteenBuyerEntity) == [OUTRA]
        with pytest.raises(points.CatalogError, match="Owner"):
            buyers.save_served_entities(session, IGREJA, ["1002"], CanteenBuyerEntity)


def test_definicoes(seller, factory):
    enter(seller, ADMIN)
    page = lambda: seller.get(CASH_URL, params={"tab": "definicoes"}).text  # noqa: E731
    assert 'name="checkin"' in page() and 'name="compradoras"' not in page()  # so a Owner serve outras
    save = lambda **data: seller.post(  # noqa: E731
        f"{CASH_URL}/definicoes", data={"limite": "10", "checkin": "sim", **data}, headers=ORIGIN)
    assert "success=" in save(impressora="1", compradoras=["1002"]).headers["location"]
    assert 'name="impressora" value="1" checked' in page()
    with factory() as session:
        row = session.get(CanteenSettings, IGREJA)
        assert (row.checkin_enabled, row.receipt_printing) == (True, True)
        assert session.scalars(select(CanteenBuyerEntity)).all() == []
    save(checkin="nao")
    enter(seller, VENDEDOR)
    state = _state(seller)
    assert (state["checkin"], state["receipt"]["printing"]) == (False, False)


def test_definicoes_da_owner_escolhem_as_entidades(client, factory, monkeypatch):  # noqa: F811
    monkeypatch.setitem(FUNCTIONS[0], "user_ids", [*FUNCTIONS[0]["user_ids"], DONO])
    with factory() as session:
        _person(session, DONO, OWNER)
        setup_canteen.activate(session, 1000)
        session.commit()
    enter(client, DONO, OWNER)
    marked = lambda text: re.findall(r'name="compradoras" value="(\d+)" checked', text)  # noqa: E731
    page = lambda: client.get(CASH_URL, params={"tab": "definicoes"}).text  # noqa: E731
    save = lambda **data: client.post(  # noqa: E731
        f"{CASH_URL}/definicoes", data={"limite": "10", "checkin": "sim", **data}, headers=ORIGIN)
    assert 'name="compradoras" value="1001"' in page() and marked(page()) == []
    assert "success=" in save(compradoras=["1001"]).headers["location"]
    assert marked(page()) == ["1001"]
    wrong = save(compradoras=["1001", "1002"], limite="500")
    assert wrong.status_code == 422 and marked(wrong.text) == ["1001", "1002"] and marked(page()) == ["1001"]
    assert save(compradoras=["9"]).status_code == 422
    assert "success=" in save().headers["location"]
    assert marked(page()) == []


# ###################################################################################
# (3) COMPROVATIVO POR EMAIL
# ###################################################################################
def _mail(client, number=1, **data):
    return _call(client, "comprovativo", {"number": number, **data})


def _texts(message):
    return [message.get_body((kind,)).get_content() for kind in ("plain", "html")]


def test_com_check_in_vai_para_o_email_da_pessoa(seller, factory, outbox):
    with factory() as session:
        save_settings(session, IGREJA, "10", "Rua Um", "Até breve", "Café da Praça", True, True, "")
        session.get(EntityMember, (IGREJA, ANA)).email = "ana.teste@exemplo.test"
        session.commit()
    sale = _done(_sale(seller, _arrive(factory)))["sale"]
    answer = _done(_mail(seller))
    assert answer["sent_to"] == "a•••@exemplo.test" and "ana.teste" not in f"{answer}{sale}"
    [message] = outbox
    assert message["To"] == "ana.teste@exemplo.test"
    assert message["Subject"] == "Café da Praça: comprovativo de venda VC00000001"
    for text in _texts(message):
        assert all(part in text for part in (
            "Café da Praça", "Rua Um", "VC00000001", "2 × Café", "1,00 €", f"Pessoa {ANA}", "Até breve",
            receipts.NOT_AN_INVOICE))


def test_sem_pessoa_escreve_se_o_email_e_uma_oferta_diz_que_o_e(seller, outbox):
    _done(_sale(seller))
    _refused(_mail(seller), "Escreva o email")
    assert _done(_mail(seller, email="cliente@exemplo.test"))["sent_to"] == "c•••@exemplo.test"
    _done(_sell(seller, (COFFEE, 1, 50), gift="Visita"))
    _done(_mail(seller, 2, email="cliente@exemplo.test"))
    plain, _ = _texts(outbox[1])
    assert "Comprovativo de oferta" in plain and "Oferta: −0,50 €" in plain and "Oferta: Visita" in plain
    _refused(_mail(seller, 99, email="a@exemplo.test"), "não existe")


def test_falha_do_email_nao_mexe_na_venda(seller, outbox, monkeypatch):
    def refuse(self, message):
        raise OSError("sem rede")

    sale = _done(_sale(seller))["sale"]
    monkeypatch.setattr(receipts.smtplib.SMTP, "send_message", refuse)
    _refused(_mail(seller, email="a@exemplo.test"), "não foi enviado", 502)
    assert seller.get(f"{URL}/vendas").json()["sales"] == [sale]
