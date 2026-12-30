"""Duas entidades com a Livraria ativa ao mesmo tempo: nenhuma ve nem muda dados da outra.

docs/specs/livraria-entidades-v1.md. As duas tem livros, caixas, vendas e pessoas com os mesmos numeros.
"""

from __future__ import annotations

from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from appgenesis.models import BookstoreBuyerEntity, BookstoreProduct, BookstoreSale, EntityModuleEntitlement
from appgenesis.modules.bookstore import buyers
from appgenesis.modules.bookstore.stock import Actor, add_movement
from appgenesis.modules.menus import MODULE_MENUS
from appgenesis.routes.entities import update_handler
from appgenesis.services.entity_module_toggles import ModuleToggleError, save_entity_module_toggles_v1
from scripts.modules.move_bookstore_entity import count_rows

from test_livraria_base_v1 import ADMIN, IGREJA, OUTRA, OWNER, client, factory  # noqa: F401 - fixtures
from test_livraria_entidades_v1 import DONO, shop  # noqa: F401 - fixture
from test_livraria_pos_v1 import _call, _close, _done, _sell, _state, _void, seller  # noqa: F401

CATALOG, STOCK, CASH, REPORTS = "/livraria/catalogo", "/livraria/compras", "/livraria/caixa", "/livraria/relatorios"


def _toggle(factory, entity_id, *keys):
    with factory() as session:
        save_entity_module_toggles_v1(session, entity_id, set(keys), ADMIN)
        session.commit()


def _go(client, user_id, entity_id):
    client.get(f"/test-login/{user_id}/{entity_id}")
    return client


def _counts(factory, entity_id):
    with factory() as session:
        return count_rows(session, entity_id)


@pytest.fixture()
def two(shop, factory):
    """A loja da Owner ja vende; a Igreja liga a sua pelo interruptor e poe la o seu livro nº 1."""
    _toggle(factory, IGREJA, "livraria")
    assert not any(_counts(factory, IGREJA).values())
    with factory() as session:
        row = BookstoreProduct(entity_id=IGREJA, number=1, title="Livro da Igreja", price=5, stock_quantity=0)
        session.add(row)
        session.commit()
        add_movement(session, row, "adjustment", 4, Actor(ADMIN, "Teste"), reason="Inicial")
        session.commit()
    return _go(shop, ADMIN, IGREJA)


# ###################################################################################
# (1) LIGAR E DESLIGAR
# ###################################################################################
def test_ligar_da_uma_loja_propria_e_termina_a_ligacao(two, factory):
    assert {two.get(menu.route).status_code for menu in MODULE_MENUS.values()} == {200}
    with factory() as session:
        assert not session.scalars(select(BookstoreBuyerEntity)).all()
        assert buyers.store_of(session, IGREJA) == IGREJA and buyers.store_of(session, OWNER) == OWNER
        assert buyers.buyer_entities(session, OWNER) == [OWNER]


def test_desligar_guarda_os_dados_e_exige_a_caixa_fechada(two, factory):
    _done(_call(two, "abrir", {"amount": 0}))
    with pytest.raises(ModuleToggleError, match="caixa aberta"):
        _toggle(factory, IGREJA)
    _done(_close(two, 0))
    before = _counts(factory, IGREJA)
    _toggle(factory, IGREJA)
    assert {two.get(menu.route).status_code for menu in MODULE_MENUS.values()} == {403}
    assert _counts(factory, IGREJA) == before
    _toggle(factory, IGREJA, "livraria")
    assert "Livro da Igreja" in two.get(CATALOG).text


# ###################################################################################
# (2) CADA LOJA SO VE E SO MUDA O SEU
# ###################################################################################
def test_vender_numa_loja_nao_toca_na_outra(two, factory):
    owner_before = _counts(factory, OWNER)
    assert _state(two)["cash"] is None  # a caixa da Owner esta aberta
    _done(_call(two, "abrir", {"amount": 1000}))
    _done(_sell(two, (1, 1, 500), tendered=500))
    assert _counts(factory, OWNER) == owner_before
    with factory() as session:
        stock = {row.entity_id: row.stock_quantity for row in session.scalars(
            select(BookstoreProduct).where(BookstoreProduct.number == 1))}
        assert stock[IGREJA] == 3
        [sale] = session.scalars(select(BookstoreSale)).all()
        assert sale.entity_id == IGREJA

    _go(two, DONO, OWNER)
    assert _void(two, 1).status_code == 409  # a venda nº 1 e da Igreja
    assert _state(two)["cash"]["expected"] == 20000
    _done(_sell(two, (1, 1, 789), tendered=1000))
    with factory() as session:
        numbers = {(row.entity_id, row.number, row.status) for row in session.scalars(select(BookstoreSale))}
    assert len(numbers) == 2 and {number for _, number, _ in numbers} == {1}
    assert _counts(factory, IGREJA)["sales"] == 1


def test_ecras_e_excel_so_mostram_a_propria_loja(two, factory):
    _done(_call(two, "abrir", {"amount": 0}))
    _done(_sell(two, (1, 1, 500), tendered=500))
    _go(two, DONO, OWNER)
    _done(_sell(two, (1, 1, 789), tendered=1000))

    def everything():
        pages = [two.get(path) for path in (CATALOG, STOCK, f"{STOCK}?tab=movimentos", CASH, REPORTS, "/livraria/pos")]
        assert {page.status_code for page in pages} == {200}
        book = load_workbook(BytesIO(two.get(f"{REPORTS}/excel").content))
        cells = " ".join(str(value) for sheet in book for row in sheet.values for value in row if value is not None)
        return " ".join(page.text for page in pages) + cells

    owner = everything()
    igreja = (_go(two, ADMIN, IGREJA), everything())[1]
    assert "Livro A" in owner and "Livro da Igreja" not in owner
    assert "Livro da Igreja" in igreja and "Livro A" not in igreja and "Livro B" not in igreja


# ###################################################################################
# (3) GRAVAR A ENTIDADE: so a Owner, e so com o grupo no formulario
# ###################################################################################
FORM = {
    "entity_id": str(OUTRA), "name": "Outra", "tax_id": "0", "email": "geral@example.test", "responsible_name": "Teste",
    "door_number": "1", "address": "Rua", "city": "Braga", "freguesia": "Teste", "postal_code": "0000-000",
    "country": "Portugal", "phone": "+351900000000", "enabled_module_keys": "livraria",
}


@pytest.mark.parametrize(("manages", "context", "extra", "expected"), [
    # Processos adicionais so ligam com o Owner e com a entidade 1000 como contexto (perfil-modulo-v1).
    (True, OWNER, {"module_toggles_present": "1"}, ["active"]),
    (True, IGREJA, {"module_toggles_present": "1"}, []),
    (False, OWNER, {"module_toggles_present": "1"}, []),
    (True, OWNER, {}, []),
])
def test_gravar_a_entidade(client, factory, monkeypatch, manages, context, extra, expected):
    monkeypatch.setattr(update_handler, "SessionLocal", factory)
    monkeypatch.setattr(update_handler, "get_session_entity_id", lambda *_: context)
    monkeypatch.setattr(update_handler, "get_current_user", lambda *_: {"id": ADMIN, "login_email": "a@x.pt"})
    monkeypatch.setattr(update_handler, "is_admin_user", lambda *_: True)
    monkeypatch.setattr(update_handler, "is_entity_within_permissions", lambda *_: True)
    monkeypatch.setattr(
        update_handler, "get_user_entity_permissions", lambda *_: {"can_manage_tenant_structure": manages})
    response = client.post("/entities/update", data={**FORM, **extra}, headers={"Origin": "http://testserver"})
    assert response.status_code == 303 and "entity_success" in response.headers["location"]
    with factory() as session:
        assert list(session.scalars(select(EntityModuleEntitlement.status).where(
            EntityModuleEntitlement.entity_id == OUTRA))) == expected
