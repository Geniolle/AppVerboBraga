"""Ponto de venda da Cantina num browser a serio: menus, stock partilhado, oferta e compra paga da gaveta.

Traz o seu servidor e a sua base de dados em memoria: nao precisa da aplicacao a correr nem de contas.
Com CANTINA_SHOTS=<pasta> guarda imagens dos ecras, para os ver.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytest.importorskip("selenium")
import uvicorn  # noqa: E402
from selenium import webdriver  # noqa: E402
from selenium.common.exceptions import WebDriverException  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402
from selenium.webdriver.support.ui import WebDriverWait  # noqa: E402

from sqlalchemy import select  # noqa: E402

from appgenesis.models import BookstoreCheckin, CanteenProduct  # noqa: E402
from appgenesis.modules.bookstore import points  # noqa: E402
from appgenesis.modules.canteen.catalog import save_item  # noqa: E402

from test_cantina_base_v1 import (  # noqa: E402, F401 - client e factory sao fixtures
    ADMIN, FUNCTIONS, IGREJA, OWNER, SEM_PERFIL, _person, client, factory, setup_canteen,
)
from test_cantina_checkin_email_v1 import outbox  # noqa: E402, F401 - fixture
from test_cantina_pos_v1 import CAKE, COFFEE, MENU, _settings, _stock, seller  # noqa: E402, F401 - fixtures


def _driver():
    for name in ("Chrome", "Edge"):
        options = getattr(webdriver, f"{name}Options")()
        for argument in ("--headless=new", "--window-size=1280,800", "--disable-gpu", "--no-sandbox"):
            options.add_argument(argument)
        options.set_capability("goog:loggingPrefs" if name == "Chrome" else "ms:loggingPrefs", {"browser": "ALL"})
        try:
            return getattr(webdriver, name)(options=options)
        except WebDriverException:
            continue
    pytest.skip("Sem Chrome nem Edge neste ambiente.")


class Pos:
    """O ecra, como quem vende o usa."""

    def __init__(self, driver, url):
        self.driver, self.url, self.wait = driver, url, WebDriverWait(driver, 15)

    def open(self, path):
        self.driver.get(self.url + path)

    def shot(self, name):
        if os.environ.get("CANTINA_SHOTS"):
            self.driver.save_screenshot(str(Path(os.environ["CANTINA_SHOTS"]) / f"{name}.png"))

    def press(self, action, value=None):
        css = f'[data-action="{action}"]' + ("" if value is None else f'[data-value="{value}"]')
        self.wait.until(lambda driver: [row for row in driver.find_elements(By.CSS_SELECTOR, css) if row.is_enabled()])
        self.driver.execute_script("arguments[0].click()", self.driver.find_element(By.CSS_SELECTOR, css))

    def type(self, css, text):
        self.wait.until(lambda driver: driver.find_elements(By.CSS_SELECTOR, css))
        self.driver.find_element(By.CSS_SELECTOR, css).send_keys(text)

    def sees(self, text):
        self.wait.until(lambda driver: text in driver.find_element(By.TAG_NAME, "body").text, f"Não aparece: {text}")

    def errors(self):
        return [row["message"] for row in self.driver.get_log("browser")
                if row["level"] == "SEVERE" and "favicon" not in row["message"]]


@pytest.fixture()
def pos(seller):  # noqa: F811
    driver = _driver()
    server = uvicorn.Server(uvicorn.Config(seller.app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    screen = Pos(driver, f"http://127.0.0.1:{port}")
    screen.open(f"/test-login/{ADMIN}/{IGREJA}")
    yield screen
    driver.quit()
    server.should_exit = True
    thread.join(10)


def test_grupo_abre_os_tipos_e_junta_o_escolhido(pos, factory):  # noqa: F811
    with factory() as session:
        group = save_item(session, IGREJA, "group", "Lanche")
        for row in session.scalars(select(CanteenProduct).where(CanteenProduct.number.in_([CAKE, COFFEE]))):
            row.group_id = group.id
        session.commit()
    pos.open("/cantina/pos")
    pos.sees("2 tipos")
    cards = pos.driver.find_elements(By.CSS_SELECTOR, ".pos-shelves .pos-book")
    assert not {str(CAKE), str(COFFEE)} & {card.get_attribute("data-value") for card in cards}
    pos.shot("grupo-cartao")
    pos.press("group", "Lanche")
    pos.shot("grupo")
    pos.press("take", CAKE)
    assert not pos.driver.find_elements(By.CSS_SELECTOR, ".pos-sheet")
    badge = pos.driver.find_element(By.CSS_SELECTOR, '[data-action="group"] [data-badge]')
    assert badge.is_displayed() and badge.text == "1"
    assert pos.errors() == []


def test_vender_menu_oferecer_e_pagar_uma_compra(pos, factory):  # noqa: F811
    pos.open("/cantina/pos")
    pos.sees("Bolos e café")
    pos.sees("2 × Bolo + Café")
    # O botao Combos mostra so os combos, e cada um tem a etiqueta em todas as listas.
    cards = lambda: [card.get_attribute("data-value") for card in pos.driver.find_elements(By.CSS_SELECTOR, ".pos-book")]
    everything = cards()
    assert len(pos.driver.find_elements(By.CSS_SELECTOR, ".pos-book .pos-combo")) == 1
    pos.press("filter", "category:*combos")
    assert cards() == [str(MENU)]
    pos.shot("combos")
    pos.press("filter", "category:")
    assert cards() == everything and len(everything) > 1
    pos.press("take", MENU)
    pos.press("take", COFFEE)
    pos.sees("2,50 €")
    pos.shot("venda")
    # Sem imagem, o nome ve-se uma vez: no quadrado de cor.
    title = pos.driver.find_element(By.CSS_SELECTOR, f'.pos-book[data-value="{COFFEE}"] > .pos-title')
    assert title.size["width"] <= 1 and title.size["height"] <= 1
    pos.press("charge")
    pos.press("exact")
    pos.shot("pagar")
    pos.press("pay")
    pos.sees("VC00000001")
    pos.press("next")
    assert _stock(factory)["Café"] == 8

    pos.press("take", CAKE)
    pos.press("gift")
    pos.press("gift-reason", "Visitante")
    # So o motivo escolhido leva o visto verde.
    checks = pos.driver.execute_script(
        "return [...document.querySelectorAll('[data-action=\"gift-reason\"]')]"
        ".map((row) => [row.dataset.value, getComputedStyle(row, '::after').backgroundColor])")
    assert [name for name, color in checks if color == "rgb(31, 122, 73)"] == ["Visitante"]
    pos.shot("oferta")
    pos.press("give-away")
    pos.sees("Oferta registada")
    pos.press("next")
    assert _stock(factory)["Bolo"] == 2

    pos.press("cash")
    pos.sees("1 venda e 1 oferta")
    pos.press("go-cash", "expense")
    pos.press("digit", "2")
    pos.type("#pos-notes", "Leite")
    pos.shot("compra")
    pos.press("move-cash")
    pos.sees("Compra registada na caixa")
    pos.press("back")
    pos.press("cash")
    pos.press("go-cash", "fechar")
    pos.sees("Compras pagas da gaveta")
    pos.sees("10,50 €")
    pos.shot("fechar")
    assert pos.errors() == []


def test_check_in_e_comprovativo_por_email(pos, factory, outbox, monkeypatch):  # noqa: F811
    tokens, create = [], points.create_checkin

    def spy(*args):
        row, token = create(*args)
        tokens.append(token)
        return row, token

    def arrive():
        """A pessoa le o QR do ecra e confirma."""
        seen = len(tokens)
        pos.press("checkin")
        pos.wait.until(lambda driver: driver.find_elements(By.CSS_SELECTOR, ".pos-qr img"))
        pos.shot("checkin")
        assert len(tokens) == seen + 1
        with factory() as session:
            points.claim_checkin(session, IGREJA, SEM_PERFIL, tokens[-1])
            session.commit()
        # Pelo painel: o aviso do check-in anterior pode ainda estar no ecra.
        pos.wait.until(lambda driver: driver.find_elements(By.CSS_SELECTOR, ".pos-guest"))

    monkeypatch.setattr(points, "create_checkin", spy)
    shown = lambda css: [row for row in pos.driver.find_elements(By.CSS_SELECTOR, css) if row.is_displayed()]  # noqa: E731
    pos.open("/cantina/pos")

    # Com check-in, o comprovativo segue sozinho.
    pos.press("take", COFFEE)
    arrive()
    assert shown(".pos-guest") and not shown("[data-pos-checkin]")
    pos.shot("com-checkin")
    pos.driver.refresh()
    pos.sees(f"Pessoa {SEM_PERFIL}")
    pos.press("charge")
    pos.press("exact")
    pos.press("pay")
    pos.sees("Comprovativo de venda n.º VC00000001")
    pos.sees("Enviado para u•••@x.pt")
    pos.shot("fim-enviado")
    assert [message["To"] for message in outbox] == [f"u{SEM_PERFIL}@x.pt"]
    assert not shown('[data-action="print"]')
    pos.press("next")
    assert not shown(".pos-guest") and shown("[data-pos-checkin]")

    # Sem check-in, escreve-se o email.
    pos.press("take", COFFEE)
    pos.press("charge")
    pos.press("exact")
    pos.press("pay")
    pos.sees("VC00000002")
    pos.press("mail")
    pos.sees("Escreva o email do cliente")
    pos.type("#pos-email", "cliente@exemplo.test")
    for width, height in ((390, 844), (820, 1180), (1280, 800)):
        pos.driver.execute_cdp_cmd(
            "Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
        time.sleep(0.3)
        pos.shot(f"fim-{width}")
        assert pos.driver.execute_script("return document.documentElement.scrollWidth") <= width
    pos.press("mail")
    pos.sees("Enviado para c•••@exemplo.test")
    pos.press("next")

    # Uma oferta nao leva check-in, e ele nao passa para a venda seguinte.
    pos.press("take", CAKE)
    arrive()
    pos.press("gift")
    pos.press("gift-reason", "Visitante")
    pos.press("give-away")
    pos.sees("Oferta registada")
    pos.press("next")
    assert not shown(".pos-guest")

    # A credito, quem deve e quem fez check-in.
    arrive()
    pos.press("take", COFFEE)
    pos.press("charge")
    pos.driver.execute_script("[...document.querySelectorAll('[data-action=method]')].find((row) => row.textContent.includes('Crédito')).click()")
    pos.sees("fica a dever")
    pos.shot("credito")
    pos.press("pay")
    pos.sees("Fica a dever")
    pos.sees("Enviado para u•••@x.pt")
    pos.press("next")
    arrive()
    pos.sees("Deve 0,50 €")
    # Um check-in que ja nao serve: tira-se a pessoa e cobram-se os mesmos artigos.
    pos.press("take", COFFEE)
    with factory() as session:
        for row in session.scalars(select(BookstoreCheckin)):
            row.expires_at = datetime.now(timezone.utc) - timedelta(days=2)
        session.commit()
    pos.press("charge")
    pos.press("exact")
    pos.press("pay")
    pos.sees("já não serve")
    pos.shot("recusada")
    pos.press("guest-out")
    assert not shown(".pos-guest")
    pos.press("charge")
    pos.press("exact")
    pos.press("pay")
    pos.sees("Comprovativo de venda n.º")
    # A recusa (409) fica na consola do browser e e esperada.
    assert [row for row in pos.errors() if "409" not in row] == []


def test_definicoes_da_owner(pos, factory, monkeypatch):  # noqa: F811
    """So na Owner aparecem as entidades que compram."""
    monkeypatch.setitem(FUNCTIONS[0], "user_ids", [*FUNCTIONS[0]["user_ids"], 6])
    with factory() as session:
        _person(session, 6, OWNER)
        setup_canteen.activate(session, 1000)
        session.commit()
    pos.open(f"/test-login/6/{OWNER}")
    for width, height in ((390, 844), (1280, 800)):
        pos.driver.execute_cdp_cmd(
            "Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
        pos.open("/cantina/caixa?tab=definicoes")
        pos.sees("Entidades que compram aqui")
        pos.driver.execute_script("document.querySelector('#definicoes-compradoras').scrollIntoView()")
        time.sleep(0.4)
        pos.shot(f"owner-{width}")
        assert pos.driver.execute_script("return document.documentElement.scrollWidth") <= width + 1
    assert pos.errors() == []


def test_sem_vender_sem_stock_o_menu_e_o_avulso_partilham_o_limite(pos, factory):  # noqa: F811
    _settings(factory, allow_sale_without_stock=False)
    pos.open("/cantina/pos")
    pos.press("take", MENU)
    # Tocar outra vez no cartao nao muda a quantidade: so o seletor muda.
    pos.press("take", MENU)
    pos.sees("Bolos e café já está na venda")
    assert pos.driver.find_element(By.CSS_SELECTOR, f'.pos-book[data-value="{MENU}"] [data-badge]').text == "1"
    pos.press("add", MENU)
    pos.press("take", CAKE)
    pos.sees("5,00 €")
    # Cinco bolos: dois menus levam quatro e o avulso leva o quinto.
    for number, title in ((CAKE, "Bolo"), (MENU, "Bolos e café")):
        pos.press("add", number)
        pos.sees(f"{title}: o stock só dá para")
    pos.press("take", COFFEE)
    pos.sees("5,50 €")
    assert not pos.driver.find_elements(By.CSS_SELECTOR, '.pos-book[data-action="take"][data-value="3"]')  # agua sem stock


def test_no_telemovel_nada_sai_do_ecra(pos):
    pos.driver.execute_cdp_cmd(
        "Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True})
    for name, path in (("venda", "/cantina/pos"), ("menu", f"/cantina/catalogo?tab=menus&editar={MENU}"),
                       ("compras", "/cantina/compras?tab=compras&editar=1"), ("definicoes", "/cantina/caixa?tab=definicoes")):
        pos.open(path)
        pos.wait.until(lambda driver: driver.execute_script("return document.readyState") == "complete")
        time.sleep(0.4)
        pos.shot(f"m-{name}")
        width = pos.driver.execute_script("return document.documentElement.scrollWidth")
        assert width <= 391, f"{path}: {width}px"


def test_ecras_de_gestao_sem_erros(pos):
    for name, path in (
        ("artigos", "/cantina/catalogo"), ("menu", f"/cantina/catalogo?tab=menus&editar={MENU}"),
        ("compras", "/cantina/compras?tab=compras&editar=1"), ("inventario", "/cantina/compras?tab=inventario"),
        ("caixas", "/cantina/caixa?tab=caixas&editar=1"), ("definicoes", "/cantina/caixa?tab=definicoes"),
        ("importar", "/cantina/catalogo/importar"), ("relatorios", "/cantina/relatorios"),
    ):
        pos.open(path)
        pos.wait.until(lambda driver: driver.execute_script("return document.readyState") == "complete")
        time.sleep(0.4)
        pos.shot(name)
        assert pos.errors() == [], path
