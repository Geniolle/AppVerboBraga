"""Testa o widget local com Chromium e um transporte HTTP fictício, sem contas reais."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from threading import Thread

import pytest
from jinja2 import Environment, FileSystemLoader

selenium = pytest.importorskip("selenium")
from selenium import webdriver  # noqa: E402
from selenium.webdriver.chrome.service import Service  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402
from selenium.webdriver.support.ui import WebDriverWait  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("size", [(1360, 900), (390, 844)])
def test_widget_confirmation_and_cancel(size):
    binary = os.getenv("ADAM_BROWSER_BIN")
    driver_binary = os.getenv("ADAM_DRIVER_BIN")
    if not binary or not driver_binary:
        pytest.skip("Indicar Chromium e ChromeDriver locais para validação de interface.")
    template = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True).get_template("adam/widget.html")
    widget = template.render(asset_version="test")
    capabilities = [{"key":"department.create", "label":"Criar departamento", "fields":["name"], "writes":True}]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api/adam/status":
                self.json({"available":True, "can_administer":True, "settings":{"enabled":True},
                           "capabilities":capabilities, "history":[]})
                return
            if self.path.startswith("/static/"):
                path = ROOT / self.path.split("?")[0].lstrip("/")
                types = {".js":"application/javascript", ".css":"text/css", ".svg":"image/svg+xml"}
                self.send_response(200)
                self.send_header("Content-Type", types[path.suffix])
                self.end_headers()
                self.wfile.write(path.read_bytes())
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(("<html><head><meta name='viewport' content='width=device-width, initial-scale=1'>"
                              "<link rel='stylesheet' href='/static/css/adam/adam.css'></head><body>"
                              + widget + "<script src='/static/js/adam/adam.js'></script></body></html>").encode())

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path.endswith("/ask"):
                assert payload["params"]["name"] == "Crianças"
                self.json({"state":"AGUARDANDO_CONFIRMACAO", "message":"Confirme a operação",
                           "evidence":[{"name":"Crianças"}], "confirmation":"fictitious"})
            elif self.path.endswith("/confirm"):
                self.json({"state":"CANCELADO", "message":"Operação cancelada"} if payload["cancel"] else
                          {"state":"CONCLUIDO", "message":"Configuração criada"})
            else:
                self.json({"state":"SEM_ALTERACAO", "message":"Sem alterações"})

        def json(self, data):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

        def log_message(self, fmt, *args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=http.serve_forever, daemon=True)
    thread.start()
    settings = webdriver.ChromeOptions()
    settings.binary_location = binary
    settings.add_argument("--headless=new")
    settings.add_argument("--window-size=%d,%d" % size)
    if size[0] < 500:
        settings.add_experimental_option("mobileEmulation", {"deviceMetrics":{"width":size[0],"height":size[1],"pixelRatio":1}})
    settings.add_argument("--disable-gpu")
    settings.add_argument("--disable-background-networking")
    settings.set_capability("goog:loggingPrefs", {"browser":"ALL"})
    driver = None
    try:
        driver = webdriver.Chrome(service=Service(driver_binary), options=settings)
        driver.set_window_size(*size)
        driver.get(f"http://127.0.0.1:{http.server_port}")
        wait = WebDriverWait(driver, 30)
        wait.until(lambda d: d.find_element(By.CSS_SELECTOR, ".adam-toggle").is_displayed())
        driver.find_element(By.CSS_SELECTOR, ".adam-toggle").click()
        wait.until(lambda d: d.find_element(By.CSS_SELECTOR, ".adam-panel").is_displayed())
        driver.find_element(By.CSS_SELECTOR, ".adam-capabilities button").click()
        driver.find_element(By.CSS_SELECTOR, ".adam-fields input").send_keys("Crianças")
        driver.find_element(By.CSS_SELECTOR, ".adam-panel button[type=submit]").click()
        wait.until(lambda d: "Confirme a operação" in d.find_element(By.CSS_SELECTOR, ".adam-log").text)
        assert driver.find_element(By.CSS_SELECTOR, ".adam-log details").get_attribute("open") is not None
        if size[0] < 500:
            assert driver.execute_script("return window.innerWidth") == size[0]
            assert driver.execute_script("const r=document.querySelector('.adam-panel').getBoundingClientRect();return r.left >= 0 && r.right <= innerWidth")
            assert driver.execute_script("const r=document.querySelector('.adam-toggle').getBoundingClientRect();return r.left >= 0 && r.right <= innerWidth")
        if os.getenv("ADAM_SCREENSHOT_DIR"):
            target = Path(os.environ["ADAM_SCREENSHOT_DIR"])
            driver.save_screenshot(str(target / f"adam-{size[0]}.png"))
        driver.find_element(By.XPATH, "//button[text()='Cancelar']").click()
        wait.until(lambda d: "Operação cancelada" in d.find_element(By.CSS_SELECTOR, ".adam-log").text)
        driver.find_element(By.CSS_SELECTOR, ".adam-panel button[type=submit]").click()
        wait.until(lambda d: d.find_element(By.XPATH, "//button[text()='Confirmar']").is_displayed())
        driver.find_element(By.XPATH, "//button[text()='Confirmar']").click()
        wait.until(lambda d: "Configuração criada" in d.find_element(By.CSS_SELECTOR, ".adam-log").text)
        driver.find_element(By.CSS_SELECTOR, ".adam-close").click()
        assert not driver.find_element(By.CSS_SELECTOR, ".adam-panel").is_displayed()
        driver.execute_script("document.getElementById('adam-widget').hidden=true")
        assert not driver.find_element(By.CSS_SELECTOR, ".adam-toggle").is_displayed()
        assert not [entry for entry in driver.get_log("browser")
                    if entry["level"] == "SEVERE" and "favicon.ico" not in entry["message"]]
    except Exception:
        if driver is not None:
            print("Widget browser logs:", driver.get_log("browser"))
        raise
    finally:
        if driver is not None:
            driver.quit()
        http.shutdown()
        http.server_close()
