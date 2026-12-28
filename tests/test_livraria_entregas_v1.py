"""Livraria, etapa 7B: o dinheiro entregue a Tesouraria fica por confirmar ate outra pessoa o receber."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from appgenesis.models import BookstoreCashMovement
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.modules.bookstore.handovers import confirm_handover
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.services import access_filter

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, OUTRA, SEM_PERFIL, VENDEDOR, client, factory,
)
from test_livraria_pos_v1 import (  # noqa: F401 - seller e fixture
    CASH_URL, ORIGIN, _call, _close, _done, _enter, _refused, _state, seller,
)

ACTION = f"{CASH_URL}/entregas"


def _confirm(client, key, received, note=""):
    return client.post(ACTION, params={"editar": key}, data={"recebido": received, "nota": note}, headers=ORIGIN)


def _handovers(factory):
    with factory() as session:
        return session.scalars(select(BookstoreCashMovement).order_by(BookstoreCashMovement.id)).all()


@pytest.fixture()
def delivered(seller):
    """O vendedor abriu com 100 euros e entregou 70 no fecho."""
    _done(_call(seller, "abrir", {"amount": 10000}))
    assert _done(_close(seller, 10000, delivered=7000))["closed"]["delivered"] == 7000
    return seller


# ###################################################################################
# (1) FECHO
# ###################################################################################
def test_o_resto_fica_para_a_abertura_seguinte(delivered, factory):
    assert _state(delivered)["suggested_opening"] == 3000
    row, = _handovers(factory)
    assert (row.kind, row.amount, row.received_at, row.created_by_user_id) == ("closing_handover", 70, None, VENDEDOR)
    _enter(delivered, ADMIN)
    page = delivered.get(CASH_URL, params={"editar": "1"}).text
    for text in ("Entregue à Tesouraria no fecho", "70,00 €", "Ficou na gaveta", "30,00 €", "Por confirmar", "Entregas (1)"):
        assert text in page, text
    # A entrega sai depois da contagem: nao muda o que devia haver nem cria diferenca.
    assert page.count("100,00 €") >= 3


def test_fechar_sem_entregar_e_entregar_de_mais(seller, factory):
    _done(_call(seller, "abrir", {"amount": 1000}))
    _refused(_close(seller, 1000, delivered=1001), "Não pode entregar mais do que contou")
    assert _state(seller)["cash"]["number"] == 1
    _done(_close(seller, 1000))
    assert _handovers(factory) == [] and _state(seller)["suggested_opening"] == 1000


# ###################################################################################
# (2) CONFIRMACAO
# ###################################################################################
def test_outra_pessoa_confirma_uma_so_vez(delivered, factory):
    _enter(delivered, ADMIN)
    page = delivered.get(CASH_URL, params={"tab": "entregas", "editar": _handovers(factory)[0].id}).text
    assert 'name="recebido"' in page and "Sem entregas confirmadas." in page
    # O valor entregue nao vem escrito: quem recebe conta primeiro.
    assert 'value="70' not in page
    assert _confirm(delivered, 1, "70").status_code == 303
    row, = _handovers(factory)
    assert (row.received_amount, row.received_notes, row.received_by_user_id) == (70, None, ADMIN)
    again = _confirm(delivered, 1, "10", "Outra vez")
    assert again.status_code == 422 and f"já foi confirmada por Pessoa {ADMIN}" in again.text
    assert _handovers(factory)[0].received_amount == 70
    page = delivered.get(CASH_URL, params={"tab": "entregas", "editar": 1}).text
    assert "Sem entregas por confirmar." in page and 'name="recebido"' not in page and "Entregas (" not in page
    assert f"Pessoa {ADMIN} recebeu 70,00 €" in delivered.get(CASH_URL, params={"editar": "1"}).text


def test_valor_diferente_pede_nota(delivered, factory):
    _enter(delivered, ADMIN)
    for received, note, message in (
        ("65", " ", "Escreva uma nota"), ("", "", "Indique o valor recebido"), ("-1", "x", "Indique o valor recebido"),
        ("abc", "x", "Indique o valor recebido"),
    ):
        response = _confirm(delivered, 1, received, note)
        assert response.status_code == 422 and message in response.text, received
    assert _handovers(factory)[0].received_at is None
    assert _confirm(delivered, 1, "65,50", "Faltava uma nota").status_code == 303
    page = delivered.get(CASH_URL, params={"tab": "entregas", "editar": 1}).text
    for text in ("65,50 €", "−4,50 €", "Faltava uma nota"):
        assert text in page, text


def test_quem_entregou_nao_confirma(seller, factory):
    """Nem no fecho, nem numa retirada a meio da caixa."""
    _enter(seller, ADMIN)
    _done(_call(seller, "abrir", {"amount": 5000}))
    _done(_call(seller, "movimento", {"kind": "handover", "amount": 2000, "notes": "Cofre"}))
    _done(_close(seller, 3000, delivered=1000))
    assert [row.kind for row in _handovers(factory)] == ["handover", "closing_handover"]
    for key in (1, 2):
        response = _confirm(seller, key, "20" if key == 1 else "10")
        assert response.status_code == 422 and "não pode confirmar" in response.text
    page = seller.get(CASH_URL, params={"tab": "entregas", "editar": 1}).text
    assert "Foi você quem entregou" in page and 'name="recebido"' not in page and "Cofre" in page
    with factory() as session:
        assert confirm_handover(session, IGREJA, 1, "20", "", Actor(VENDEDOR, "Outra")).received_amount == 20


def test_so_com_editar_no_menu_caixa(delivered, factory, monkeypatch):
    assert _confirm(delivered, 1, "70").status_code == 403
    _enter(delivered, SEM_PERFIL)
    assert _confirm(delivered, 1, "70").status_code == 403
    monkeypatch.setattr(access_filter.AuthorizationProfileAdminRepository, "list_rows", lambda self, s, context=None: [
        {"key": "p_pos", "status": "ativo", "menu_origin": "livraria_caixa", "authorization_level": "v2:exibir,criar"}])
    _enter(delivered, VENDEDOR)
    page = delivered.get(CASH_URL, params={"tab": "entregas", "editar": 1})
    assert page.status_code == 200 and 'name="recebido"' not in page.text
    assert _confirm(delivered, 1, "70").status_code == 403
    assert _handovers(factory)[0].received_at is None


def test_so_entregas_desta_entidade(delivered, factory):
    _done(_call(delivered, "abrir", {"amount": 3000}))
    _done(_call(delivered, "movimento", {"kind": "reinforcement", "amount": 500, "notes": "Trocos"}))
    with factory() as session:
        for entity_id, key in ((OUTRA, 1), (IGREJA, 2), (IGREJA, 99)):
            with pytest.raises(CatalogError, match="já não existe"):
                confirm_handover(session, entity_id, key, "70", "", Actor(ADMIN, "Admin"))
    _enter(delivered, ADMIN)
    for key in ("2", "99", "x"):
        assert _confirm(delivered, key, "5").status_code == 404
        assert delivered.get(CASH_URL, params={"tab": "entregas", "editar": key}).status_code == 404


@pytest.mark.parametrize("values", [
    {"received_by_user_id": VENDEDOR}, {"received_amount": Decimal("60")}, {"received_by_name": None},
])
def test_a_base_de_dados_tambem_recusa(delivered, factory, values):
    with factory() as session:
        row = session.get(BookstoreCashMovement, 1)
        for name, value in {
            "received_at": datetime.now(timezone.utc), "received_amount": Decimal("70"),
            "received_by_user_id": ADMIN, "received_by_name": "Admin", **values,
        }.items():
            setattr(row, name, value)
        with pytest.raises(IntegrityError):
            session.flush()
