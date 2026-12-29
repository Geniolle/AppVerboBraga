"""Livraria: check-in por QR, pontos e vouchers. docs/specs/livraria-pontos-v1.md"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import func, select

from appgenesis.models import (
    BookstoreCheckin, BookstorePoint, BookstoreProduct, BookstoreSale, BookstoreSaleLine, BookstoreVoucher, EntityUser,
)
from appgenesis.modules.bookstore import points
from appgenesis.modules.bookstore.buyers import Buyer
from appgenesis.modules.bookstore.settings import save_points
from appgenesis.modules.bookstore.stock import Actor, add_movement
from appgenesis.routes import mobile_routes
from appgenesis.services import mobile_bookstore, mobile_home, mobile_sessions
from appgenesis.services.support_account import SUPPORT_ACCOUNT_DOMAIN

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, DE_OUTRA, IGREJA, OUTRA, SEM_EXIBIR, SEM_PERFIL, VENDEDOR, client, factory,
)
from test_livraria_credito_v1 import _receive, people  # noqa: F401 - people e fixture automatica
from test_livraria_pos_v1 import (  # noqa: F401 - manager e seller sao fixtures
    CARD, CASH_URL, ORIGIN, URL, _call, _done, _enter, _pay, _refused, _state, _void, manager, seller,
)

ANA, RUI = SEM_PERFIL, SEM_EXIBIR
BOOK = (2, 1, 2000)


@pytest.fixture(autouse=True)
def shop(seller, factory):
    """Uma caixa aberta, livros a chegar e as regras: 1 ponto por euro, 40 pontos dao 5 euros em compras de 10."""
    with factory() as session:
        save_points(session, IGREJA, True, "1", "40", "5", "10", "30")
        for row in session.scalars(select(BookstoreProduct).where(
                BookstoreProduct.entity_id == IGREJA, BookstoreProduct.is_active.is_(True))):
            add_movement(session, row, "adjustment", 50, Actor(ADMIN, "Teste"), reason="Mais")
        session.commit()
    _done(_call(seller, "abrir", {"amount": 20000}))


def _qr(client, factory):
    """(id, codigo): o codigo so existe no QR, por isso cria-se com o servico."""
    with factory() as session:
        row, token = points.create_checkin(session, IGREJA, Actor(VENDEDOR, "Teste"))
        session.commit()
        return row.id, token


def _claim(factory, token, user=ANA, entity_id=IGREJA):
    with factory() as session:
        points.claim_checkin(session, entity_id, user, token)
        session.commit()


def _arrive(client, factory, user=ANA):
    checkin, token = _qr(client, factory)
    _claim(factory, token, user)
    return checkin


def _sale(client, *lines, checkin=None, voucher=None, off=0, credit=False, request_id=None, customer=None):
    lines = lines or (BOOK,)
    total = sum(row[1] * row[2] for row in lines) - off
    payments = [{"method": _state(client)["credit"]["id"], "amount": total}] if credit else _pay(client, (CARD, total, None))
    return _call(client, "venda", {
        "request_id": request_id or str(uuid4()), "payments": payments, "checkin": checkin, "voucher": voucher,
        "lines": [dict(zip(("book", "quantity", "price", "percent"), row)) for row in lines],
        **({"customer": customer} if customer else {}),
    })


def _wallet(factory, user=ANA):
    with factory() as session:
        mine = points.wallet(session, IGREJA, Buyer(IGREJA, user))
        return mine.points, [row.id for row in mine.vouchers]


def _rich(client, factory, user=ANA):
    """Compra de 40 euros: um voucher e zero pontos."""
    _done(_sale(client, (2, 2, 2000), checkin=_arrive(client, factory, user)))
    balance, [voucher] = _wallet(factory, user)
    assert balance == 0
    return voucher


# ###################################################################################
# (1) CHECK-IN
# ###################################################################################
def test_o_qr_mostra_a_pessoa_so_depois_de_confirmar(seller, factory):
    created = _done(_call(seller, "checkin", {}))
    assert "state" not in created and created["checkin"]["image"].startswith("data:image/svg+xml")
    number = created["checkin"]["id"]
    status = f"{URL}/checkin?numero={number}"
    assert seller.get(status).json()["stage"] == "waiting"
    checkin, token = _qr(seller, factory)
    with factory() as session:
        assert token not in {row.token_hash for row in session.scalars(select(BookstoreCheckin))}
    _claim(factory, token)
    answer = seller.get(f"{URL}/checkin?numero={checkin}").json()
    assert answer["stage"] == "ready"
    assert answer["guest"] == {"id": checkin, "name": f"Pessoa {ANA}", "points": 0, "due": 0, "vouchers": []}
    # Outra pessoa do balcao nao segue um codigo que nao e seu.
    _enter(seller, ADMIN)
    assert seller.get(f"{URL}/checkin?numero={checkin}").json()["stage"] == "expired"


def test_um_codigo_serve_uma_pessoa_e_acaba(seller, factory):
    _, token = _qr(seller, factory)
    _claim(factory, token)
    _claim(factory, token)  # a resposta perdeu-se e a app repetiu
    with pytest.raises(points.CatalogError, match="já não serve"):
        _claim(factory, token, RUI)
    checkin, late = _qr(seller, factory)
    with factory() as session:
        session.get(BookstoreCheckin, checkin).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        session.commit()
    with pytest.raises(points.CatalogError, match="já não serve"):
        _claim(factory, late)
    with pytest.raises(points.CatalogError, match="já não serve"):
        _claim(factory, "inventado")


def test_o_codigo_e_so_da_entidade(seller, factory):
    _, token = _qr(seller, factory)
    with pytest.raises(points.CatalogError, match="Este código é de Igreja"):
        _claim(factory, token, DE_OUTRA, OUTRA)
    with pytest.raises(points.CatalogError, match="não pode fazer check-in"):
        _claim(factory, token, DE_OUTRA)
    with factory() as session:
        session.get(EntityUser, (IGREJA, RUI)).login_email = f"x@{SUPPORT_ACCOUNT_DOMAIN}"
        session.commit()
    with pytest.raises(points.CatalogError, match="não pode fazer check-in"):
        _claim(factory, token, RUI)


def test_a_pagina_do_qr(seller, factory):
    _, token = _qr(seller, factory)
    page, buyer = f"/livraria/checkin/{token}", TestClient(seller.app, follow_redirects=False)
    out = buyer.get(page)
    assert out.status_code == 200 and f"appgenesis://checkin?t={token}" in out.text and "<form" not in out.text
    assert out.headers["cache-control"] == "no-store"
    assert buyer.post(page, headers=ORIGIN).status_code == 401
    _enter(buyer, DE_OUTRA, OUTRA)
    assert "<form" not in buyer.get(page).text
    assert buyer.post(page, headers=ORIGIN).status_code == 409
    _enter(buyer, ANA)
    assert "Fazer check-in" in buyer.get(page).text  # abrir nao gasta o codigo
    assert buyer.post(page).status_code == 403  # pedido de outro site
    done = buyer.post(page, headers=ORIGIN)
    assert done.status_code == 200 and "Check-in feito" in done.text and "Faltam 40 para um voucher" in done.text
    assert buyer.get(page).status_code == 404


def test_check_in_desligado(seller, factory):
    checkin, token = _qr(seller, factory)
    with factory() as session:
        save_points(session, IGREJA, False, "1", "40", "5", "10", "30")
        session.commit()
    assert _state(seller)["points"] is False
    assert _call(seller, "checkin", {}).status_code == 409
    with pytest.raises(points.CatalogError, match="desligado"):
        _claim(factory, token)
    _refused(_sale(seller, checkin=checkin), "desligado")
    _done(_sale(seller))


# ###################################################################################
# (2) PONTOS E VOUCHERS
# ###################################################################################
def test_a_compra_com_check_in_da_pontos_e_um_voucher(seller, factory):
    sale = _done(_sale(seller, (1, 1, 789), checkin=_arrive(seller, factory)))["sale"]
    assert (sale["customer"], sale["points"]) == (f"Pessoa {ANA}", 7)
    assert _wallet(factory) == (7, [])
    _done(_sale(seller, (2, 4, 2000)))  # sem check-in nao ha pontos
    assert _wallet(factory) == (7, [])
    _done(_sale(seller, (2, 4, 2000), checkin=_arrive(seller, factory)))
    balance, vouchers = _wallet(factory)
    assert (balance, len(vouchers)) == (7, 2)


def test_um_check_in_serve_uma_venda(seller, factory):
    checkin, token = _qr(seller, factory)
    _refused(_sale(seller, checkin=checkin), "já não serve")  # por confirmar
    _claim(factory, token)
    _done(_sale(seller, checkin=checkin))
    _refused(_sale(seller, checkin=checkin), "já não serve")
    _refused(_sale(seller, checkin=999), "já não serve")


def test_o_voucher_e_um_desconto_dividido_pelos_livros(seller, factory):
    voucher = _rich(seller, factory)
    request_id = str(uuid4())
    checkin = _arrive(seller, factory)
    lines = ((1, 1, 789, 1000), (2, 1, 2000))
    # 7,89 com 10 % sao 7,10; mais 20,00; menos 5,00.
    body = dict(checkin=checkin, voucher=voucher, off=79 + 500, request_id=request_id)
    sale = _done(_sale(seller, *lines, **body))["sale"]
    assert (sale["total"], sale["discount"], sale["voucher"], sale["points"]) == (2210, 579, 500, 22)
    with factory() as session:
        rows = session.scalars(select(BookstoreSaleLine).where(BookstoreSaleLine.voucher_amount > 0)).all()
        assert sum(row.voucher_amount for row in rows) == Decimal("5.00") and len(rows) == 2
        assert all(row.line_total == row.quantity * row.unit_price - row.discount_amount for row in rows)
    assert _wallet(factory) == (22, [])
    # A resposta perdeu-se: o mesmo pedido devolve a mesma venda, com o check-in e o voucher ja gastos.
    assert _done(_sale(seller, *lines, **body))["sale"]["number"] == sale["number"]
    _refused(_sale(seller, *lines, **{**body, "voucher": None, "off": 79}), "com outros valores")
    _refused(_sale(seller, checkin=_arrive(seller, factory), voucher=voucher, off=500), "voucher já não serve")


def test_o_voucher_vale_ate_ao_fim_do_dia_mostrado(seller, factory):
    voucher = _rich(seller, factory)
    with factory() as session:
        until = session.get(BookstoreVoucher, voucher).expires_at.replace(tzinfo=timezone.utc)
    until = until.astimezone(ZoneInfo("Europe/Lisbon"))
    assert (until.date() - datetime.now(ZoneInfo("Europe/Lisbon")).date()).days == 30
    assert (until.hour, until.minute) == (23, 59)


def test_voucher_recusado(seller, factory):
    voucher = _rich(seller, factory)
    _refused(_sale(seller, voucher=voucher, off=500), "precisa do check-in")
    _refused(_sale(seller, checkin=_arrive(seller, factory, RUI), voucher=voucher, off=500), "voucher já não serve")
    _refused(_sale(seller, (1, 1, 789), checkin=_arrive(seller, factory), voucher=voucher, off=500), "compra de 10,00 €")
    assert _wallet(factory) == (0, [voucher])
    with factory() as session:
        session.get(BookstoreVoucher, voucher).expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        session.commit()
    _refused(_sale(seller, checkin=_arrive(seller, factory), voucher=voucher, off=500), "voucher já não serve")


@pytest.mark.parametrize("totals,amount", [
    (["0.01", "0.01", "9.98"], "5"), (["3.33", "3.33", "3.34"], "5"), (["10.01"], "10"), (["0.50"] * 21, "9.99"),
])
def test_a_divisao_do_voucher_nunca_passa_da_linha(totals, amount):
    lines = [Decimal(row) for row in totals]
    shares = points.voucher_shares(lines, Decimal(amount))
    assert sum(shares) == Decimal(amount)
    assert all(0 <= share <= line for share, line in zip(shares, lines))


# ###################################################################################
# (3) CREDITO E ANULACAO
# ###################################################################################
def test_a_credito_os_pontos_entram_quando_fica_pago(seller, factory):
    _refused(_sale(seller, checkin=_arrive(seller, factory), credit=True, customer={"member": RUI}), "é a pessoa que o fez")
    checkin = _arrive(seller, factory)
    request_id = str(uuid4())
    sale = _done(_sale(seller, checkin=checkin, credit=True, request_id=request_id))["sale"]
    assert (sale["customer"], sale["due"], sale["points"]) == (f"Pessoa {ANA}", 2000, 20)
    _done(_receive(seller, sale["number"], 2000, 500))
    assert _wallet(factory) == (0, [])
    _done(_receive(seller, sale["number"], 1500))
    assert _wallet(factory) == (20, [])
    _done(_sale(seller, checkin=checkin, credit=True, request_id=request_id))
    assert _wallet(factory) == (20, [])


def test_anular_tira_os_pontos_e_o_voucher_por_usar(manager, factory):
    _rich(manager, factory)
    _done(_void(manager, 1, returned=True))
    assert _wallet(factory) == (0, [])
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(BookstorePoint)) == 4
        assert session.scalars(select(BookstoreVoucher)).one().cancelled_at is not None


def test_anular_depois_de_gastar_o_voucher(manager, factory):
    voucher = _rich(manager, factory)
    _done(_sale(manager, checkin=_arrive(manager, factory), voucher=voucher, off=500))
    _done(_void(manager, 1, returned=True))
    assert _wallet(factory) == (15 - 40, [])
    # Ao anular a segunda, o voucher volta; mas foi pago com pontos que ja nao existem, por isso cancela-se.
    _done(_void(manager, 2, returned=True))
    assert _wallet(factory) == (0, [])


def test_anular_devolve_o_voucher_usado(manager, factory):
    voucher = _rich(manager, factory)
    _done(_sale(manager, checkin=_arrive(manager, factory), voucher=voucher, off=500))
    _done(_void(manager, 2, returned=True))
    assert _wallet(factory) == (0, [voucher])
    _done(_sale(manager, checkin=_arrive(manager, factory), voucher=voucher, off=500))


def test_anular_uma_venda_a_credito_por_pagar_nao_mexe_nos_pontos(manager, factory):
    _done(_sale(manager, checkin=_arrive(manager, factory), credit=True))
    _done(_void(manager, 1))
    assert _wallet(factory) == (0, [])


# ###################################################################################
# (4) DEFINICOES, RELATORIO E APP
# ###################################################################################
def test_definicoes(client, factory):
    _enter(client, ADMIN)
    form = {"pontos": "sim", "por_euro": "2", "por_livro": "0", "por_voucher": "50", "valor": "2,50", "minimo": "5", "dias": "60"}
    assert client.post(f"{CASH_URL}/pontos", data=form, headers=ORIGIN).status_code == 303
    page = client.get(f"{CASH_URL}?tab=campanhas").text
    assert 'value="2,50"' in page and 'value="5,00"' in page
    bad = client.post(f"{CASH_URL}/pontos", data={**form, "minimo": "2,50"}, headers=ORIGIN)
    assert bad.status_code == 422 and "maior do que o valor do voucher" in bad.text
    for name, value in (("por_euro", "0"), ("por_voucher", "x"), ("valor", "0"), ("dias", "")):
        assert client.post(f"{CASH_URL}/pontos", data={**form, name: value}, headers=ORIGIN).status_code == 422
    # O outro formulario continua a gravar sozinho.
    other = {"limite": "15", "cabecalho": "", "rodape": ""}
    assert client.post(f"{CASH_URL}/definicoes", data=other, headers=ORIGIN).status_code == 303
    assert 'value="2,50"' in client.get(f"{CASH_URL}?tab=campanhas").text


def test_relatorio_de_clientes(manager, factory):
    _done(_sale(manager, checkin=_arrive(manager, factory)))
    _done(_sale(manager, (2, 3, 2000), checkin=_arrive(manager, factory)))
    _done(_sale(manager, checkin=_arrive(manager, factory, RUI)))
    _done(_sale(manager))
    _done(_void(manager, 3, returned=True))
    _enter(manager, ADMIN)
    excel = manager.get("/livraria/relatorios/excel?tab=clientes")
    cells = [[cell.value for cell in row] for row in load_workbook(BytesIO(excel.content)).active.iter_rows()]
    ana = next(row for row in cells if row[0] == f"Pessoa {ANA}")
    assert ana[1] == 2 and ana[3:6] == [0, 2, 80]
    assert next(row for row in cells if row[0] == f"Pessoa {RUI}")[1] == 0
    page = manager.get("/livraria/relatorios?tab=clientes").text
    assert f"Pessoa {ANA}" in page and "Compras sem cliente" in page


def test_a_app_faz_o_check_in_e_mostra_os_vouchers(seller, factory, monkeypatch):
    actor = SimpleNamespace(entity_id=IGREJA, entity_user_id=ANA, user_id=ANA)
    monkeypatch.setattr(mobile_routes, "SessionLocal", factory)
    monkeypatch.setattr(mobile_sessions, "authenticate_access_token", lambda session, token: actor)
    head = {"Authorization": "Bearer x"}
    path = "/api/mobile/v1/bookstore/checkin"
    checkin, token = _qr(seller, factory)
    assert seller.post(path, json={"token": token}, headers=head).json()["message"].startswith("Check-in feito")
    refused = seller.post(path, json={"token": "outro"}, headers=head)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "CHECKIN_RECUSADO"
    _done(_sale(seller, (2, 2, 2000), checkin=checkin))
    with factory() as session:
        [card] = mobile_home._bookstore_cards(session, actor)
        assert card["scan"] is True
        assert [row["text"] for row in card["groups"][0]["rows"]] == ["0 pontos", "Voucher de 5,00 €"]
        # Cada pessoa so ve o que e seu, e sem o modulo ativo nao ha cartao.
        assert mobile_bookstore.points_view(session, IGREJA, RUI)["vouchers"] == []
        assert mobile_bookstore.points_view(session, OUTRA, DE_OUTRA) is None


def test_repetir_uma_venda_anulada_com_voucher_diz_que_foi_anulada(manager, factory):
    voucher = _rich(manager, factory)
    body = dict(checkin=_arrive(manager, factory), voucher=voucher, off=500, request_id=str(uuid4()))
    _done(_sale(manager, **body))
    _done(_void(manager, 2, returned=True))
    _refused(_sale(manager, **body), "foi anulada")
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(BookstoreSale)) == 2
