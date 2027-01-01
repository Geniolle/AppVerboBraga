"""Livraria: o comprovativo da venda por email. docs/specs/livraria-pos-v1.md"""

from __future__ import annotations

import logging
import smtplib
from types import SimpleNamespace

import pytest

from appgenesis.models import BookstoreSettings, EntityMember
from appgenesis.modules.bookstore import receipts
from appgenesis.services.support_account import SUPPORT_ACCOUNT_DOMAIN

from test_livraria_base_v1 import ADMIN, IGREJA, client, factory  # noqa: F401
from test_livraria_credito_v1 import _credit, _receive
from test_livraria_pos_v1 import (  # noqa: F401 - seller e fixture
    CARD, CASH_URL, ORIGIN, URL, _call, _done, _enter, _only, _refused, _sell, _state, _void, seller,
)

ANA, RUI, SUPORTE = 901, 902, 904


@pytest.fixture(autouse=True)
def people(seller, factory):
    with factory() as session:
        session.add_all([
            EntityMember(entity_id=IGREJA, id=ANA, full_name="Ana <b>Conceição</b>", email="ana.teste@exemplo.test"),
            EntityMember(entity_id=IGREJA, id=RUI, full_name="Rui Teste"),
            EntityMember(entity_id=IGREJA, id=SUPORTE, full_name="Suporte", email=f"x@{SUPPORT_ACCOUNT_DOMAIN}"),
        ])
        session.commit()
    _done(_call(seller, "abrir", {"amount": 0}))


@pytest.fixture()
def outbox(monkeypatch):
    """O servidor de email de teste: guarda as mensagens em vez de as enviar."""
    sent = []

    class Server:
        def __init__(self, host, port, timeout):
            assert timeout < 20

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


def _mail(client, number=1, **data):
    return _call(client, "comprovativo", {"number": number, **data})


def _texts(message):
    return [message.get_body((kind,)).get_content() for kind in ("plain", "html")]


def test_vai_para_o_email_da_pessoa_e_o_ecra_so_ve_parte_dele(seller, outbox):
    sale = _done(_credit(seller))["sale"]
    assert sale["person"] is True and "ana.teste" not in str(sale)
    answer = _done(_mail(seller))
    assert answer["sent_to"] == "a•••@exemplo.test" and "ana.teste" not in str(answer) and "state" not in answer
    [message] = outbox
    assert message["To"] == "ana.teste@exemplo.test" and "VS00000001" in message["Subject"]
    for text in _texts(message):
        assert "VS00000001" in text and "20,00 €" in text and "Falta pagar" in text and "Livro B" in text
        assert receipts.NOT_AN_INVOICE in text
    assert "Ana &lt;b&gt;Conceição&lt;/b&gt;" in _texts(message)[1]


def test_depois_de_pagar_a_divida_o_comprovativo_diz_o(seller, outbox):
    _done(_credit(seller))
    _done(_receive(seller, 1, 2000))
    _done(_mail(seller))
    plain, _ = _texts(outbox[0])
    assert "Falta pagar" not in plain and "Dinheiro, " in plain


def test_email_escrito_a_mao_nao_se_guarda(seller, outbox, factory):
    sale = _done(_sell(seller, (1, 2, 789, 1000), tendered=2000))["sale"]
    assert sale["person"] is False
    _refused(_mail(seller), "Escreva o email")
    assert _done(_mail(seller, email=" cliente@exemplo.test "))["sent_to"] == "c•••@exemplo.test"
    plain, _ = _texts(outbox[0])
    assert "2 × Livro A: 15,78 €" in plain and "Desconto: −1,58 €" in plain and "Troco: 5,80 €" in plain
    assert "cliente@exemplo.test" not in str(seller.get(f"{URL}/vendas").json())
    _enter(seller, ADMIN)
    _done(_void(seller, 1))
    _done(_mail(seller, email="cliente@exemplo.test"))
    assert all("ANULADA" in text for text in _texts(outbox[1]))


@pytest.mark.parametrize("email", [
    "sem-arroba", "a@b", "a@b.pt\nBcc: outro@exemplo.test", "a@b.pt,c@d.pt", "Nome <a@b.pt>", f"{'a' * 250}@b.pt"])
def test_email_invalido_nao_envia(seller, outbox, email):
    _done(_sell(seller, (1, 1, 789), method=CARD))
    _refused(_mail(seller, email=email), "não é válido")
    assert outbox == []


def test_pessoa_sem_email_e_conta_de_suporte(seller, outbox, factory):
    _done(_credit(seller, customer={"member": RUI}))
    _refused(_mail(seller), "não tem email")
    with factory() as session:
        row = session.get(EntityMember, (IGREJA, RUI))
        row.email = f"x@{SUPPORT_ACCOUNT_DOMAIN}"
        session.commit()
    _refused(_mail(seller), "não tem email")
    assert outbox == []


def test_falha_do_email_nao_mexe_na_venda_nem_mostra_o_endereco(seller, outbox, monkeypatch, caplog):
    sale = _done(_credit(seller))["sale"]

    def refuse(self, message):
        raise smtplib.SMTPRecipientsRefused({"ana.teste@exemplo.test": (550, b"nao")})

    monkeypatch.setattr(receipts.smtplib.SMTP, "send_message", refuse)
    with caplog.at_level(logging.DEBUG):
        _refused(_mail(seller), "não foi enviado", 502)
    assert "SMTPRecipientsRefused" in caplog.text and "ana.teste" not in caplog.text
    assert seller.get(f"{URL}/vendas").json()["sales"] == [sale]


def test_so_a_propria_loja_e_so_quem_vende(seller, outbox, monkeypatch):
    _done(_sell(seller, (1, 1, 789), method=CARD))
    _refused(_mail(seller, 99, email="a@exemplo.test"), "não existe")
    _only(monkeypatch, "exibir")
    _refused(_mail(seller, email="a@exemplo.test"), "Não tem permissão", 403)
    assert outbox == []


def test_imprimir_so_com_impressora_nas_definicoes(seller, factory):
    assert _state(seller)["receipt"]["printing"] is False
    _enter(seller, ADMIN)
    save = lambda **data: seller.post(f"{CASH_URL}/definicoes", data={"limite": "10", **data}, headers=ORIGIN)  # noqa: E731
    assert "success=" in save(impressora="1").headers["location"]
    page = seller.get(CASH_URL, params={"tab": "definicoes"}).text
    assert 'name="impressora" value="1" checked' in page
    with factory() as session:
        assert session.get(BookstoreSettings, IGREJA).receipt_printing is True
    assert 'name="impressora" value="1" checked' in save(impressora="1", limite="x").text
    save()
    _enter(seller)
    assert _state(seller)["receipt"]["printing"] is False
