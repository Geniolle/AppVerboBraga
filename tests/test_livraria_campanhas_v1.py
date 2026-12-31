"""Livraria: campanhas e pontos por livro. docs/specs/livraria-campanhas-v1.md"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select

from appgenesis.models import BookstoreCampaign, BookstoreProduct, BookstoreSale, BookstoreSaleLine
from appgenesis.modules.bookstore import campaigns, catalog, purchases
from appgenesis.modules.bookstore.campaigns import CampaignInput, save_campaign
from appgenesis.modules.bookstore.settings import save_points
from appgenesis.routes import mobile_routes
from appgenesis.services import mobile_bookstore, mobile_home, mobile_sessions

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, DE_OUTRA, IGREJA, OUTRA, SEM_PERFIL, VENDEDOR, client, factory,
)
from test_livraria_credito_v1 import _receive, people  # noqa: F401 - people e fixture automatica
from test_livraria_pontos_v1 import _arrive, _wallet, shop  # noqa: F401 - shop e fixture automatica
from test_livraria_pos_v1 import (  # noqa: F401 - manager e seller sao fixtures
    CARD, CASH_URL, ORIGIN, _call, _done, _enter, _pay, _refused, _state, manager, seller,
)

ANA = SEM_PERFIL
DAY = date(2026, 7, 15)
FORM = {
    "nome": "Verão", "mensagem": "Leve um livro.", "tipo": "discount", "valor": "20", "categoria": "",
    "checkin": "nao", "inicio": "2026-07-15", "fim": "2026-07-15", "estado": "ativo",
}


@pytest.fixture(autouse=True)
def day(monkeypatch):
    monkeypatch.setattr(campaigns, "today", lambda: DAY)


def _campaign(factory, name="Verão", kind="discount", value="20", **values):
    data = {"starts_on": "2026-07-15", "ends_on": "2026-07-15", "message": "Só hoje.", **values}
    with factory() as session:
        row = save_campaign(session, IGREJA, CampaignInput(name=name, kind=kind, value=value, **data))
        session.commit()
        return row.id


def _category(factory, name, number=2):
    """Uma categoria nova, com este livro."""
    with factory() as session:
        row = catalog.save_item(session, IGREJA, "category", name)
        session.scalar(select(BookstoreProduct).where(
            BookstoreProduct.entity_id == IGREJA, BookstoreProduct.number == number)).category_id = row.id
        session.commit()
        return str(row.id)


def _book(client, number=2):
    return next(row for row in _state(client)["books"] if row["number"] == number)


def _sale(client, total, quantity=1, percent=0, campaign=0, request_id=None, **extra):
    """O livro 2, a 20 euros."""
    return _call(client, "venda", {
        "request_id": request_id or str(uuid4()), "payments": _pay(client, (CARD, total, None)), **extra,
        "lines": [{"book": 2, "quantity": quantity, "price": 2000, "percent": percent, "campaign": campaign}],
    })


# ###################################################################################
# (1) DESCONTO NO PONTO DE VENDA
# ###################################################################################
def test_o_desconto_da_campanha_passa_o_limite_de_quem_vende(seller, factory):
    _campaign(factory)
    assert (_book(seller)["campaign"], _book(seller)["campaign_guest"]) == (2000, 2000)
    assert _state(seller)["campaigns"] == [{"name": "Verão", "offer": "20 % de desconto"}]
    sale = _done(_sale(seller, 1600, campaign=2000))["sale"]
    assert (sale["total"], sale["discount"], sale["campaigns"]) == (1600, 400, ["Verão"])
    # Quem vende continua com o seu limite, de 10 %.
    _refused(_sale(seller, 1500, percent=2500, campaign=2000), "o desconto vai até")


def test_campanha_e_desconto_de_quem_vende_nao_se_somam(manager, factory):
    _campaign(factory, value="5")
    assert _done(_sale(manager, 1900, percent=300, campaign=500))["sale"]["campaigns"] == ["Verão"]
    # O maior e o de quem vende: a campanha nao fica escrita na venda.
    assert _done(_sale(manager, 1800, percent=1000, campaign=500))["sale"]["campaigns"] == []


def test_a_campanha_mudou_entre_o_ecra_e_a_venda(seller, factory, monkeypatch):
    row_id = _campaign(factory, value="10")
    # O ecra ainda nao sabia da campanha.
    _refused(_sale(seller, 2000), "As campanhas mudaram")
    monkeypatch.setattr(campaigns, "today", lambda: DAY + timedelta(days=1))
    # 10 % tambem e o limite de quem vende: uma campanha acabada nao passa por desconto dele.
    answer = _refused(_sale(seller, 1800, campaign=1000), "As campanhas mudaram")
    assert answer["state"]["campaigns"] == [] and answer["state"]["books"][0]["campaign"] == 0
    with factory() as session:
        assert session.scalars(select(BookstoreSale)).all() == [] and session.get(BookstoreCampaign, row_id)


def test_repetir_o_pedido_depois_de_a_campanha_acabar(seller, factory, monkeypatch):
    _campaign(factory)
    body = {"campaign": 2000, "request_id": str(uuid4())}
    first = _done(_sale(seller, 1600, **body))["sale"]["number"]
    monkeypatch.setattr(campaigns, "today", lambda: DAY + timedelta(days=1))
    assert _done(_sale(seller, 1600, **body))["sale"]["number"] == first


def test_vale_a_maior_e_so_na_categoria(seller, factory):
    category = _category(factory, "Bíblia")
    _campaign(factory, value="10")
    _campaign(factory, name="Bíblias", value="25", category_id=category)
    books = {row["number"]: row["campaign"] for row in _state(seller)["books"]}
    assert books.pop(2) == 2500 and set(books.values()) == {1000}
    assert "25 % de desconto em Bíblia" in [row["offer"] for row in _state(seller)["campaigns"]]
    assert _done(_sale(seller, 1500, campaign=2500))["sale"]["campaigns"] == ["Bíblias"]


def test_so_com_check_in_e_com_voucher(manager, factory):
    _campaign(factory, value="50", only_checkin=True)
    assert (_book(manager)["campaign"], _book(manager)["campaign_guest"]) == (0, 5000)
    _refused(_sale(manager, 1000, campaign=5000), "As campanhas mudaram")
    # 80 euros pagos dao dois vouchers.
    _done(_sale(manager, 8000, quantity=8, campaign=5000, checkin=_arrive(manager, factory)))
    points, vouchers = _wallet(factory)
    assert points == 0 and len(vouchers) == 2
    sale = _done(_sale(
        manager, 1500, quantity=2, campaign=5000, checkin=_arrive(manager, factory), voucher=vouchers[0]))["sale"]
    assert (sale["discount"], sale["voucher"], sale["points"]) == (2500, 500, 15)
    with factory() as session:
        line = session.scalars(select(BookstoreSaleLine).order_by(BookstoreSaleLine.id.desc())).first()
        assert line.campaign_name == "Verão"


def test_os_dias_sao_os_de_lisboa(seller, factory, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.moment.astimezone(tz)

    monkeypatch.setattr(purchases, "datetime", Clock)
    monkeypatch.setattr(campaigns, "today", purchases.today)
    _campaign(factory)
    for hour, minute, percent in ((22, 59, 0), (23, 0, 2000)):
        Clock.moment = datetime(2026, 7, 14, hour, minute, tzinfo=timezone.utc)
        assert _book(seller)["campaign"] == percent
    for hour, minute, percent in ((22, 59, 2000), (23, 0, 0)):
        Clock.moment = datetime(2026, 7, 15, hour, minute, tzinfo=timezone.utc)
        assert _book(seller)["campaign"] == percent


# ###################################################################################
# (2) PONTOS
# ###################################################################################
def _rule(factory, per_euro, per_book, enabled=True):
    with factory() as session:
        save_points(session, IGREJA, enabled, per_euro, "40", "5", "10", "30", per_book)
        session.commit()


def test_um_livro_um_ponto(manager, factory):
    _rule(factory, "0", "1")
    assert _done(_sale(manager, 6000, quantity=3, checkin=_arrive(manager, factory)))["sale"]["points"] == 3
    _rule(factory, "1", "2")
    assert _done(_sale(manager, 4000, quantity=2, checkin=_arrive(manager, factory)))["sale"]["points"] == 44


def test_pontos_a_multiplicar_so_na_categoria_e_a_credito(manager, factory):
    _rule(factory, "0", "1")
    _campaign(factory, name="Triplo", kind="points", value="3", category_id=_category(factory, "Bíblia"))
    other = next(row for row in _state(manager)["books"] if row["number"] != 2)
    credit = _state(manager)["credit"]["id"]
    total = 4000 + other["price"]
    sale = _done(_call(manager, "venda", {
        "request_id": str(uuid4()), "checkin": _arrive(manager, factory),
        "payments": [{"method": credit, "amount": total}],
        "lines": [{"book": 2, "quantity": 2, "price": 2000},
                  {"book": other["number"], "quantity": 1, "price": other["price"]}],
    }))["sale"]
    assert sale["points"] == 7 and _wallet(factory)[0] == 0
    _done(_receive(manager, sale["number"], total, total))
    assert _wallet(factory)[0] == 7


# ###################################################################################
# (3) ECRA
# ###################################################################################
def _save(client, key=None, **data):
    query = f"?editar={key}" if key else ""
    return client.post(f"{CASH_URL}/campanhas{query}", data={**FORM, **data}, headers=ORIGIN)


def test_criar_editar_inativar_e_eliminar(client, factory):
    _enter(client, ADMIN)
    assert _save(client).status_code == 303
    page = client.get(f"{CASH_URL}?tab=campanhas").text
    assert "20 % de desconto" in page and "A decorrer" in page and "Regra dos pontos" in page
    with factory() as session:
        key = session.scalar(select(BookstoreCampaign.id))
    assert 'value="2026-07-15"' in client.get(f"{CASH_URL}?tab=campanhas&editar={key}").text
    # So se elimina uma inativa.
    assert "error=" in _save(client, key, operacao="eliminar").headers["location"]
    assert _save(client, key, valor="12,5", inicio="2026-07-20", fim="2026-07-31").status_code == 303
    page = client.get(f"{CASH_URL}?tab=campanhas").text
    assert "12,5 % de desconto" in page and "Agendada" in page
    _save(client, key, inicio="2026-07-01", fim="2026-07-14")
    assert "Terminada" in client.get(f"{CASH_URL}?tab=campanhas").text
    _save(client, key, estado="inativo")
    assert "success=" in _save(client, key, operacao="eliminar").headers["location"]
    with factory() as session:
        assert session.scalars(select(BookstoreCampaign)).all() == []


@pytest.mark.parametrize("data,message", [
    ({"nome": " "}, "Indique o nome"),
    ({"tipo": "outro"}, "Escolha o tipo"),
    ({"valor": "0"}, "percentagem"),
    ({"valor": "100"}, "percentagem"),
    ({"tipo": "points", "valor": "1"}, "de 2 a 10"),
    ({"tipo": "points", "valor": "2,5"}, "de 2 a 10"),
    ({"tipo": "notice", "mensagem": ""}, "precisa da mensagem"),
    ({"inicio": ""}, "Primeiro dia"),
    ({"fim": "2026-07-14"}, "antes do primeiro"),
    ({"categoria": "999"}, "Escolha uma categoria"),
])
def test_valores_recusados_voltam_ao_formulario(client, data, message):
    _enter(client, ADMIN)
    answer = _save(client, **data)
    assert answer.status_code == 422 and message in answer.text


def test_uma_categoria_em_campanha_nao_se_elimina(client, factory):
    category = _category(factory, "Bíblia")
    _category(factory, "Outra")
    _campaign(factory, category_id=category)
    with factory() as session:
        catalog.save_item(session, IGREJA, "category", "Bíblia", False, int(category))
        with pytest.raises(catalog.CatalogError, match="campanhas"):
            catalog.delete_item(session, IGREJA, "category", int(category))


def test_sem_permissao_ou_de_outra_entidade_nao_grava(client, factory):
    key = _campaign(factory)
    _enter(client, VENDEDOR)
    assert _save(client).status_code == 403 and _save(client, key).status_code == 403
    with factory() as session:
        with pytest.raises(catalog.CatalogError, match="já não existe"):
            save_campaign(session, OUTRA, CampaignInput(
                name="X", value="5", starts_on="2026-07-15", ends_on="2026-07-15"), key)


# ###################################################################################
# (4) APP
# ###################################################################################
def test_a_app_recebe_as_campanhas_de_hoje(seller, factory, monkeypatch):
    monkeypatch.setattr(mobile_routes, "SessionLocal", factory)
    monkeypatch.setattr(mobile_routes.mobile_home, "list_home_cards", lambda *_: [])
    monkeypatch.setattr(mobile_routes.mobile_home, "bell_for", lambda *_: {"pending_total": 0, "support_unread_total": 0, "items": []})
    actor = SimpleNamespace(entity_id=IGREJA, entity_user_id=ANA, user_id=ANA)
    monkeypatch.setattr(mobile_sessions, "authenticate_access_token", lambda session, token: actor)
    key = _campaign(factory, value="10")
    _campaign(factory, name="Amanhã", starts_on="2026-07-16", ends_on="2026-07-20")
    _campaign(factory, name="Dobro", kind="points", value="2", ends_on="2026-07-20", message="")
    _campaign(factory, name="Feira", kind="notice", value="", ends_on="2026-07-21", message="Sábado às 10h.")
    answer = seller.get("/api/mobile/v1/home", headers={"Authorization": "Bearer x"}).json()
    assert answer["campaigns"][0] == {
        "id": key, "title": "Verão", "offer": "10 % de desconto", "message": "Só hoje.", "until": "Só hoje"}
    assert [(row["title"], row["offer"], row["until"]) for row in answer["campaigns"][1:]] == [
        ("Dobro", "2 vezes os pontos", "Até 20/07/2026"), ("Feira", "", "Até 21/07/2026")]
    with factory() as session:
        cards = mobile_home._bookstore_cards(session, actor)
        assert [card["key"] for card in cards] == ["livraria-campanhas", "livraria-pontos"]
        assert cards[1]["note"] == "Com check-in, ganha 1 ponto por cada euro."
        assert mobile_bookstore.campaigns_view(session, OUTRA) == []
    # Com os pontos desligados, o desconto continua e os pontos a dobrar nao se anunciam.
    _rule(factory, "1", "0", enabled=False)
    with factory() as session:
        assert [row["title"] for row in mobile_bookstore.campaigns_view(session, IGREJA)] == ["Verão", "Feira"]
        assert [card["key"] for card in mobile_home._bookstore_cards(session, actor)] == ["livraria-campanhas"]
    _enter(seller, ADMIN)
    assert "Check-in desligado" in seller.get(f"{CASH_URL}?tab=campanhas").text
