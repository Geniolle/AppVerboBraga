"""Ponto de venda da Cantina num browser a serio: menus, stock partilhado, oferta e compra paga da gaveta.

Traz o seu servidor e a sua base de dados em memoria: nao precisa da aplicacao a correr nem de contas.
Com CANTINA_SHOTS=<pasta> guarda imagens dos ecras, para os ver.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("selenium")
import uvicorn  # noqa: E402
from selenium import webdriver  # noqa: E402
from selenium.common.exceptions import WebDriverException  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402
from selenium.webdriver.support.ui import WebDriverWait  # noqa: E402

from sqlalchemy import select  # noqa: E402

from appgenesis.models import CanteenProduct  # noqa: E402
from appgenesis.modules.canteen.catalog import save_item  # noqa: E402

from test_cantina_base_v1 import ADMIN, IGREJA, client, factory  # noqa: E402, F401 - fixtures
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
    pos.press("add", CAKE)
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
    pos.press("add", MENU)
    pos.press("add", COFFEE)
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

    pos.press("add", CAKE)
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


def test_sem_vender_sem_stock_o_menu_e_o_avulso_partilham_o_limite(pos, factory):  # noqa: F811
    _settings(factory, allow_sale_without_stock=False)
    pos.open("/cantina/pos")
    for _ in range(2):
        pos.press("add", MENU)
    pos.press("add", CAKE)
    pos.sees("5,00 €")
    # Cinco bolos: dois menus levam quatro e o avulso leva o quinto.
    for number, title in ((CAKE, "Bolo"), (MENU, "Bolos e café")):
        pos.press("add", number)
        pos.sees(f"{title}: o stock só dá para")
    pos.press("add", COFFEE)
    pos.sees("5,50 €")
    assert not pos.driver.find_elements(By.CSS_SELECTOR, '.pos-book[data-action="add"][data-value="3"]')  # agua sem stock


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
