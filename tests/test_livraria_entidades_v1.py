"""Livraria de uma entidade com compradores de outra. docs/specs/livraria-entidades-v1.md

As pessoas das duas entidades tem o mesmo numero: so a entidade as distingue.
"""

from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook
from PIL import Image
from sqlalchemy import func, select

from appgenesis.config.settings import settings as app_settings
from appgenesis.models import (
    BookstoreBuyerEntity, BookstoreProduct, BookstoreSale, BookstoreStockMovement, EntityMember,
    EntityModuleEntitlement, EntityUser,
)
from appgenesis.modules.bookstore import buyers, credit, points
from appgenesis.modules.bookstore.buyers import Buyer
from appgenesis.modules.bookstore.settings import save_points, store_identity
from appgenesis.modules.bookstore.stock import Actor
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.services import mobile_bookstore, mobile_home
from scripts.modules.move_bookstore_entity import MoveError, count_rows, move

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, FUNCTIONS, IGREJA, OUTRA, OWNER, SEM_PERFIL, _person, client, factory,
)
from test_livraria_pos_v1 import CASH_URL, ORIGIN, URL, _call, _done, _sell, _state, seller  # noqa: F401
from test_livraria_pontos_v1 import _sale

DONO, ANA = 6, SEM_PERFIL
ANA_IGREJA, ANA_LOJA = Buyer(IGREJA, ANA), Buyer(OWNER, ANA)


def _move(factory, sales=1, cash=1, commit=True):
    with factory() as session:
        result = move(session, 1001, 1000, "Verbo Shop", sales, cash)
        session.commit() if commit else session.rollback()
        return result


@pytest.fixture()
def shop(seller, factory, monkeypatch):
    """A livraria ja mudou da Igreja para a Owner; vende o DONO."""
    monkeypatch.setitem(FUNCTIONS[0], "user_ids", [*FUNCTIONS[0]["user_ids"], DONO])
    with factory() as session:
        _person(session, DONO, OWNER)
        session.add(EntityMember(entity_id=OWNER, id=ANA, full_name="Ana da Loja"))
        session.flush()
        session.add(EntityUser(entity_id=OWNER, id=ANA, member_id=ANA, login_email="ana@loja.pt", account_status="active"))
        session.commit()
    _done(_call(seller, "abrir", {"amount": 20000}))
    _done(_sell(seller, (1, 1, 789), tendered=1000))
    _move(factory)
    with factory() as session:
        save_points(session, OWNER, True, "1", "20", "5", "10", "30")
        session.commit()
    seller.get(f"/test-login/{DONO}/{OWNER}")
    _done(_call(seller, "abrir", {"amount": 20000}))
    return seller


def _arrive(factory, buyer):
    with factory() as session:
        row, token = points.create_checkin(session, OWNER, Actor(DONO, "Teste"))
        assert points.claim_checkin(session, buyer.entity_id, buyer.member_id, token) == buyer
        session.commit()
        return row.id


# ###################################################################################
# (1) A MUDANCA
# ###################################################################################
def test_a_mudanca_leva_os_livros_e_apaga_as_vendas(seller, factory):
    with factory() as session:
        before = count_rows(session, IGREJA)
        stock = dict(session.execute(select(BookstoreProduct.id, BookstoreProduct.stock_quantity)).all())
    _done(_call(seller, "abrir", {"amount": 0}))
    _done(_sell(seller, (1, 1, 789), tendered=1000))
    _move(factory, commit=False)
    with factory() as session:
        assert count_rows(session, OWNER)["products"] == 0
    with pytest.raises(MoveError, match="Há 1 vendas"):
        _move(factory, sales=0)
    _move(factory)
    with factory() as session:
        after = count_rows(session, OWNER)
        assert not any(count_rows(session, IGREJA).values())
        assert after["products"] == before["products"] and after["purchases"] == before["purchases"]
        assert after["sales"] == after["cash_sessions"] == 0
        assert dict(session.execute(select(BookstoreProduct.id, BookstoreProduct.stock_quantity)).all()) == stock
        assert not session.scalar(select(func.count()).where(BookstoreStockMovement.kind == "sale"))
        assert store_identity(session, OWNER)[0] == "Verbo Shop"
        assert {row.entity_id: row.status for row in session.scalars(select(EntityModuleEntitlement))} == {
            OWNER: "active", IGREJA: "inactive"}
        assert buyers.store_of(session, IGREJA) == buyers.store_of(session, OWNER) == OWNER
        assert buyers.store_of(session, OUTRA) is None
    with pytest.raises(MoveError, match="não está ativa"):
        _move(factory)


def test_os_menus_so_aparecem_na_loja(shop):
    assert _state(shop)["receipt"]["entity"] == "Verbo Shop"
    shop.get(f"/test-login/{ADMIN}/{IGREJA}")
    assert {shop.get(menu.route).status_code for menu in MODULE_MENUS.values()} == {403}


# ###################################################################################
# (2) DUAS PESSOAS COM O MESMO NUMERO
# ###################################################################################
def test_pontos_e_vouchers_nao_se_misturam(shop, factory):
    checkin = _arrive(factory, ANA_IGREJA)
    guest = shop.get(f"{URL}/checkin?numero={checkin}").json()["guest"]
    assert guest["name"] == f"Pessoa {ANA}" and guest["due"] == 0
    assert _done(_sale(shop, checkin=checkin))["sale"]["customer"] == f"Pessoa {ANA}"
    with factory() as session:
        [voucher] = points.wallet(session, OWNER, ANA_IGREJA).vouchers
        assert points.wallet(session, OWNER, ANA_LOJA) == points.Wallet()
    other = _arrive(factory, ANA_LOJA)
    guest = shop.get(f"{URL}/checkin?numero={other}").json()["guest"]
    assert guest["name"] == "Ana da Loja" and guest["vouchers"] == []
    assert _sale(shop, checkin=other, voucher=voucher.id, off=500).status_code == 409
    _done(_sale(shop, checkin=other))
    excel = shop.get("/livraria/relatorios/excel?tab=clientes")
    cells = [[cell.value for cell in row] for row in load_workbook(BytesIO(excel.content)).active.iter_rows()]
    assert {row[0]: row[1] for row in cells if row[0] in ("Ana da Loja", f"Pessoa {ANA}")} == {
        "Ana da Loja": 1, f"Pessoa {ANA}": 1}


def test_dividas_nao_se_misturam(shop, factory):
    found = _done(_call(shop, "clientes", {"text": "Pessoa"}))["customers"]
    mine = next(row for row in found if row["member"] == ANA)
    assert (mine["entity"], mine["place"]) == (IGREJA, "Igreja")
    assert not any(row.get("entity") == OUTRA for row in found)
    _done(_sale(shop, credit=True, customer={"entity": IGREJA, "member": ANA}))
    with factory() as session:
        assert credit.buyer_due(session, OWNER, ANA_IGREJA) == 20 and credit.buyer_due(session, OWNER, ANA_LOJA) == 0
        sale = session.scalars(select(BookstoreSale)).one()
        assert (sale.entity_id, sale.customer_entity_id, sale.customer_member_id) == (OWNER, IGREJA, ANA)
    [found] = _done(_call(shop, "clientes", {"text": "Ana da Loja"}))["customers"]
    assert found["due"] == 0 and found["place"] == "Contactos"
    refused = _sale(shop, credit=True, customer={"entity": OUTRA, "member": 5})
    assert refused.status_code == 409 and "Contactos" in refused.json()["error"]


# ###################################################################################
# (3) APP E PAGINA DO QR
# ###################################################################################
def test_a_app_de_quem_compra_mostra_a_loja(shop, factory):
    with factory() as session:
        _, token = points.create_checkin(session, OWNER, Actor(DONO, "Teste"))
        session.commit()
        actor = SimpleNamespace(entity_id=IGREJA, entity_user_id=ANA, user_id=ANA)
        assert mobile_bookstore.check_in(session, actor, token)["message"].startswith("Check-in feito")
        [card] = mobile_home._bookstore_cards(session, actor)
        assert card["scan"] is True and card["groups"][0]["rows"][0]["text"] == "0 pontos"
        with pytest.raises(points.CatalogError, match="código é de Verbo Shop"):
            points.claim_checkin(session, OUTRA, 5, token)
        assert mobile_bookstore.points_view(session, OUTRA, 5) is None


def test_a_pagina_do_qr_serve_quem_compra(shop, factory):
    with factory() as session:
        _, token = points.create_checkin(session, OWNER, Actor(DONO, "Teste"))
        session.commit()
    page = f"/livraria/checkin/{token}"
    shop.get(f"/test-login/5/{OUTRA}")
    assert "não compra em Verbo Shop" in shop.get(page).text
    shop.get(f"/test-login/{ANA}/{IGREJA}")
    assert "Verbo Shop" in shop.get(page).text and "<form" in shop.get(page).text
    done = shop.post(page, headers=ORIGIN)
    assert done.status_code == 200 and "Verbo Shop" in done.text and "0 pontos" in done.text


# ###################################################################################
# (4) DEFINICOES
# ###################################################################################
def test_definicoes_da_loja(shop, factory, monkeypatch, tmp_path):
    monkeypatch.setattr(type(app_settings), "BOOKSTORE_COVERS_DIR", tmp_path, raising=False)
    object.__setattr__(app_settings, "BOOKSTORE_COVERS_DIR", tmp_path)
    page = shop.get(CASH_URL, params={"tab": "definicoes"}).text
    assert 'value="Verbo Shop"' in page and 'value="1001" checked' in page and 'value="1002">' in page
    image = BytesIO()
    Image.new("RGBA", (40, 40), (10, 20, 30, 0)).save(image, "PNG")
    form = {"limite": "10", "cabecalho": "", "rodape": "", "loja": "Loja Nova", "compradoras": ["1001", "1002"]}
    save = lambda files=None, **data: shop.post(  # noqa: E731
        f"{CASH_URL}/definicoes", data={**form, **data}, files=files, headers=ORIGIN)
    assert save({"logotipo": ("l.png", image.getvalue(), "image/png")}).status_code == 303
    with factory() as session:
        name, logo = store_identity(session, OWNER)
        assert name == "Loja Nova" and logo.startswith("/static/bookstore/")
        assert buyers.served_entities(session, OWNER) == [IGREJA, OUTRA]
    assert len(list(tmp_path.iterdir())) == 1 and logo in shop.get(URL).text
    assert _state(shop)["receipt"]["logo"] == logo
    with factory() as session:
        _, token = points.create_checkin(session, OWNER, Actor(DONO, "Teste"))
        session.commit()
    assert f'src="{logo}"' in shop.get(f"/livraria/checkin/{token}").text
    bad = save({"logotipo": ("l.png", b"nada", "image/png")}, compradoras=["1002"])
    assert bad.status_code == 422 and "O logótipo não é uma imagem" in bad.text and 'value="1001">' in bad.text
    assert save(compradoras=["9"]).status_code == 422
    assert save(retirar_logotipo="1", compradoras=[]).status_code == 303
    assert not list(tmp_path.iterdir())
    with factory() as session:
        assert not session.scalar(select(func.count()).select_from(BookstoreBuyerEntity))


def test_so_a_owner_vende_a_outras_entidades(seller, factory):
    seller.get(f"/test-login/{ADMIN}/{IGREJA}")
    assert "Entidades que compram" not in seller.get(CASH_URL, params={"tab": "definicoes"}).text
    data = {"limite": "10", "compradoras": ["1002"]}
    assert seller.post(f"{CASH_URL}/definicoes", data=data, headers=ORIGIN).status_code == 303
    with factory() as session:
        assert not session.scalar(select(func.count()).select_from(BookstoreBuyerEntity))
        with pytest.raises(buyers.CatalogError, match="Só a entidade Owner"):
            buyers.save_served_entities(session, IGREJA, ["1002"])
        with pytest.raises(buyers.CatalogError, match="a sua própria livraria"):
            buyers.save_served_entities(session, OWNER, ["1001"])
