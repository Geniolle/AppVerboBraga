"""Tabelas configuraveis: arrastar a linha pela pega muda a ordem (como Subir/Descer)."""

from __future__ import annotations

from pathlib import Path

import pytest

webdriver = pytest.importorskip("selenium.webdriver")
from selenium.common.exceptions import WebDriverException  # noqa: E402
from selenium.webdriver.common.action_chains import ActionChains  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CORE_PATH = PROJECT_ROOT / "static" / "js" / "modules" / "configurable_items_manager_core_v1.js"
CSS_PATH = PROJECT_ROOT / "static" / "css" / "modules" / "configurable_items_manager_v1.css"

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><link rel="stylesheet" href="{css}"></head>
<body><div id="root"><table data-configurable-table class="configurable-items-table-v1">
<tbody data-configurable-table-body></tbody></table></div>
<script src="{core}"></script>
<script>
window.changes = [];
window.manager = window.AppGenesisConfigurableItems.createConfigurableItemsManager_v1({{
  root: document.getElementById("root"),
  columns: [{{ key: "label", label: "Nome do campo" }}],
  initialItems: [{{ key: "a", label: "Nome" }}, {{ key: "b", label: "Telefone" }},
                 {{ key: "c", label: "Email" }}, {{ key: "d", label: "Genero" }}],
  onChange: function () {{ window.changes.push(1); }}
}});
</script></body></html>"""


@pytest.fixture()
def driver(tmp_path):
    page = tmp_path / "drag.html"
    page.write_text(PAGE.format(css=CSS_PATH.as_uri(), core=CORE_PATH.as_uri()), encoding="utf-8")
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1200,900")
    options.add_argument("--no-sandbox")
    options.add_argument("--allow-file-access-from-files")
    try:
        chrome = webdriver.Chrome(options=options)
    except WebDriverException as exc:
        pytest.skip(f"Selenium Chrome indisponivel neste ambiente: {exc}")
    chrome.get(page.as_uri())
    yield chrome
    chrome.quit()


def _labels(driver) -> list[str]:
    return driver.execute_script("return window.manager.getItems().map(function (i) { return i.label; });")


def _drag(driver, source_label: str, target_label: str, below: bool) -> None:
    rows = {row.text.split("\n")[0].replace("⠿", "").strip(): row for row in
            driver.find_elements(By.CSS_SELECTOR, "tbody tr[data-configurable-item-id]")}
    handle = rows[source_label].find_element(By.CSS_SELECTOR, ".configurable-items-drag-handle-v1")
    target = rows[target_label]
    offset = target.size["height"] // 2 - 2
    (ActionChains(driver)
        .click_and_hold(handle)
        .move_to_element_with_offset(target, 0, offset if below else -offset)
        .move_to_element_with_offset(target, 1, offset if below else -offset)
        .release()
        .perform())


def test_every_row_has_a_drag_handle(driver) -> None:
    assert len(driver.find_elements(By.CSS_SELECTOR, ".configurable-items-drag-handle-v1")) == 4


def test_drag_down_puts_the_row_below_the_target(driver) -> None:
    _drag(driver, "Telefone", "Genero", below=True)
    assert _labels(driver) == ["Nome", "Email", "Genero", "Telefone"]


def test_drag_up_puts_the_row_above_the_target(driver) -> None:
    _drag(driver, "Genero", "Nome", below=False)
    assert _labels(driver) == ["Genero", "Nome", "Telefone", "Email"]


def test_drop_on_itself_keeps_the_order(driver) -> None:
    before = len(driver.execute_script("return window.changes;"))
    _drag(driver, "Email", "Email", below=True)
    assert _labels(driver) == ["Nome", "Telefone", "Email", "Genero"]
    assert len(driver.execute_script("return window.changes;")) == before
