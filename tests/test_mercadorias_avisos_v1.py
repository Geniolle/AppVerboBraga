"""Mercadorias, etapa 5: avisos no Home e no sino. docs/specs/mercadorias-v1.md"""

from __future__ import annotations

from datetime import date, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from appgenesis.models import SuppliesProduct, SuppliesSettings
from appgenesis.modules.supplies import alerts, stock
from appgenesis.modules.supplies.stock import Actor, EntryInput, ExitInput, LineInput
from appgenesis.routes.profile import page_handler
from appgenesis.services.mobile_bell import build_bell
from appgenesis.services.mobile_home import _Shape

from test_mercadorias_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, IGREJA, OUTRA, PROFILES, VENDEDOR, _department, _list_id, _product, client, factory,
)

TODAY = stock.today()
MENU = "mercadorias_movimentos"
SOON, LATE = date(2027, 2, 1), date(2027, 9, 1)


def _day(days):
    return (TODAY + timedelta(days=days)).isoformat()


@pytest.mark.parametrize("movements,left", [
    ([(5, SOON), (3, LATE)], {SOON: 5, LATE: 3}),
    ([(3, LATE), (5, SOON), (-6, None)], {LATE: 2}),
    # O que nao tem validade sai no fim.
    ([(4, None), (5, SOON), (-6, None)], {None: 3}),
    # O que ja tinha saido antes nao gasta o que entrou depois.
    ([(10, None), (-10, None), (5, SOON)], {SOON: 5}),
    # Entrada anulada e registada de novo, depois da saida.
    ([(-2, None), (5, SOON)], {SOON: 3}),
    ([(5, SOON), (-5, None)], {}),
])
def test_o_que_sobra_de_cada_validade(movements, left):
    assert alerts.remaining_lots(movements) == left


@pytest.fixture()
def world(client, factory):
    """Devolve (entrar, sair, blocos) sobre dois produtos sem minimo."""
    with factory() as session:
        _product(session, number=1, name_key="arroz").name = "Arroz"
        _product(session, number=2, name_key="massa").name = "Massa"
        department = _department(session)
        department.is_active = True
        session.commit()
        leave = ExitInput(str(_list_id(session, "exit_reason")), str(department.id), TODAY.isoformat())
    actor = Actor(ADMIN, "Teste")

    def enter(number, quantity, expires=""):
        with factory() as session:
            document = stock.register_entry(
                session, IGREJA, uuid4().hex, EntryInput("donation", TODAY.isoformat()),
                [LineInput(number, str(quantity), expires)], actor)
            session.commit()
            return document.number

    def take(number, quantity):
        with factory() as session:
            stock.register_exit(session, IGREJA, uuid4().hex, leave, [LineInput(number, str(quantity))], actor)
            session.commit()

    def blocks(user_id=ADMIN, entity_id=IGREJA, visible=(MENU,)):
        with factory() as session:
            return {
                block["title"]: [row["about"] for row in block["rows"]]
                for block in alerts.supplies_alert_blocks_v1(
                    session, entity_id=entity_id, user_id=user_id, sidebar_menu_settings=[], visible_menu_keys=visible)
            }

    return enter, take, blocks


def _set(factory, **values):
    with factory() as session:
        row = session.scalar(select(SuppliesProduct).where(SuppliesProduct.number == 1))
        for name, value in values.items():
            setattr(row, name, value)
        session.commit()


def test_abaixo_do_minimo_desaparece_quando_se_repoe(factory, world):
    enter, _, blocks = world
    assert blocks() == {}
    _set(factory, min_stock=4)
    enter(1, 3)
    assert blocks() == {"Stock abaixo do mínimo": ["Arroz: 3 em stock, mínimo 4"]}
    enter(1, 1)
    assert blocks() == {}


def test_validade_proxima_e_ultrapassada(factory, world):
    enter, take, blocks = world
    enter(1, 2, _day(-1))
    enter(1, 3, _day(30))
    enter(1, 9, _day(31))
    enter(2, 1, _day(5))
    far, near = (TODAY + timedelta(days=days) for days in (-1, 5))
    assert blocks()["Validade dos produtos"] == [
        f"Arroz: 5 unidades, expirou a {far:%d/%m/%Y}", f"Massa: 1 unidade, expira a {near:%d/%m/%Y}"]
    take(1, 5)
    take(2, 1)
    assert blocks() == {}


def test_os_dias_de_aviso_mudam_nas_definicoes(factory, world):
    enter, _, blocks = world
    enter(1, 2, _day(10))
    assert blocks()
    with factory() as session:
        session.get(SuppliesSettings, IGREJA).expiry_warning_days = 9
        session.commit()
    assert blocks() == {}


def test_entrada_anulada_nao_avisa(factory, world):
    enter, _, blocks = world
    enter(1, 4)
    number = enter(1, 2, _day(3))
    with factory() as session:
        stock.void_document(session, IGREJA, "entry", number, "Engano", Actor(ADMIN, "Teste"))
        session.commit()
    assert blocks() == {}


@pytest.mark.parametrize("level,sees", [("v2:exibir,criar,eliminar", False), ("v2:exibir,editar", True)])
def test_so_quem_tem_editar_em_movimentos(factory, world, monkeypatch, level, sees):
    _, _, blocks = world
    _set(factory, min_stock=4)
    monkeypatch.setitem(PROFILES[0], "menu_origin", MENU)
    monkeypatch.setitem(PROFILES[0], "authorization_level", level)
    assert bool(blocks(VENDEDOR)) is sees


def test_na_app_e_so_um_cartao_informativo(factory, world):
    _set(factory, min_stock=4)
    with factory() as session:
        [block] = alerts.supplies_alert_blocks_v1(
            session, entity_id=IGREJA, user_id=ADMIN, sidebar_menu_settings=[], visible_menu_keys=(MENU,))
    card = _Shape(set()).process(block, 0)
    [row] = card["groups"][0]["rows"]
    assert (card["title"], row["text"], row["detail"]) == (
        "Stock abaixo do mínimo", "Arroz: 0 em stock, mínimo 4", "")
    assert row["open"] is None and card["open"] is None
    assert build_bell([card], 0)["pending_total"] == 0


def test_sem_menu_ou_noutra_entidade_nada(factory, world):
    _, _, blocks = world
    _set(factory, min_stock=4)
    assert blocks()
    assert blocks(visible=()) == {} and blocks(entity_id=OUTRA) == {} and blocks(user_id=None) == {}


@pytest.mark.parametrize("user_id,sees", [(ADMIN, True), (VENDEDOR, False)])
def test_no_home_e_no_sino_da_pagina_real(client, factory, world, monkeypatch, user_id, sees):
    _set(factory, min_stock=4)
    client.get(f"/test-login/{user_id}/{IGREJA}")
    with factory() as session:
        # A pagina volta a usar a sessao depois de a fechar. Sem este "with", a ligacao ficava aberta e, em Postgres,
        # bloqueava a limpeza da base no teste seguinte.
        monkeypatch.setattr(page_handler, "SessionLocal", lambda: session)
        page = client.get("/users/new?menu=home")
    assert page.status_code == 200
    # O titulo e a linha aparecem duas vezes: no cartao do Home e no popup do sino.
    assert page.text.count("Arroz: 0 em stock, mínimo 4") == (2 if sees else 0)
    assert page.text.count('href="/mercadorias/movimentos?tab=entradas"') == (2 if sees else 0)
    assert ('<span class="support-alert-badge">1</span>' in page.text) is sees
