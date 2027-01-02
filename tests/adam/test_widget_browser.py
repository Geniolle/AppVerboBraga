"""Testa o widget local com Chromium e um transporte HTTP fictício, sem contas reais."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import shutil
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlparse

import pytest
from jinja2 import Environment, FileSystemLoader

selenium = pytest.importorskip("selenium")
from selenium import webdriver  # noqa: E402
from selenium.webdriver.chrome.service import Service  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402
from selenium.webdriver.support.ui import WebDriverWait  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def form_field(name):
    """O formato de domains/adam/forms.py."""
    if name == "user":
        return {"name":"user", "label":"Colaborador", "type":"list", "options":[{"value":"#12", "label":"Ana Silva (#12)"}],
                "prompt":"Escolha um colaborador", "max_length":300, "refresh":False}
    return {"name":name, "label":{"name":"Nome", "menu":"Menu"}[name], "type":"text", "options":[], "prompt":"",
            "max_length":300, "refresh":False}


@pytest.mark.parametrize("size", [(1360, 900), (390, 844)])
def test_widget_confirmation_and_cancel(size):
    binary = os.getenv("ADAM_BROWSER_BIN") or shutil.which("google-chrome") or shutil.which("chromium")
    driver_binary = os.getenv("ADAM_DRIVER_BIN") or shutil.which("chromedriver")
    if not os.getenv("CI") and (not binary or not driver_binary):
        pytest.skip("Indicar Chromium e ChromeDriver locais para validação de interface.")
    environment = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True)
    widget = environment.get_template("adam/widget.html").render(asset_version="test")
    admin_card = environment.get_template("adam/settings_card.html").render(
        initial_menu="administrativo", initial_menu_target="#adam-settings-card",
    )
    capabilities = [
        {"key":"department.create", "label":"Criar departamento", "fields":["name"], "writes":True},
        {"key":"user.diagnose", "label":"Diagnosticar colaborador", "fields":["user"], "writes":False},
        {"key":"authorization.diagnose", "label":"Diagnosticar acesso", "fields":["user", "menu"], "writes":False},
    ]
    capabilities += [{"key":f"test.{index}", "label":f"Consulta {index}", "fields":[], "writes":False}
                     for index in range(38)]
    resets = []
    saved_settings = {"enabled":True, "execution":False, "preventive":False, "voice":False, "fill_records":False}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api/adam/status":
                self.json({"available":saved_settings["enabled"], "can_administer":True, "settings":saved_settings, "voice":saved_settings["voice"],
                           "capabilities":capabilities, "history":[]})
                return
            if self.path.startswith("/api/adam/form?"):
                query = parse_qs(urlparse(self.path).query)
                self.json({"fields":[form_field(name) for name in query["fields"][0].split(",")]})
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
                              + admin_card + widget + "<script src='/static/js/adam/adam.js'></script></body></html>").encode())

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path.endswith("/ask") and payload["message"] == "cancelar":
                resets.append(payload)
                self.json({"state":"CANCELADO", "message":"Pedido abandonado."})
            elif self.path.endswith("/ask") and payload["message"].startswith("Tira"):
                if payload["capability"] is None:
                    self.json({"state":"INCONCLUSIVO", "message":"Não tenho a certeza. Quis dizer…?", "suggested":True,
                               "capabilities":[{"key":"authorization.diagnose", "label":"Sugestão da IA", "fields":["user","menu"]}]})
                else:
                    assert payload == {"message":"Tira a Ana", "capability":"authorization.diagnose", "params":{}, "suggested":True}
                    self.json({"state":"VALIDADO", "message":"Sugestão aceite"})
            elif self.path.endswith("/ask") and payload["message"].startswith("Quem"):
                self.json({"state":"VALIDADO", "message":"Primeira resposta", "more":[{"state":"VALIDADO", "message":"Segunda resposta",
                           "steps":{"title":"O motivo", "items":[{"label":"Perfil", "text":"<b>Leitura</b>."}]}}]})
            elif self.path.endswith("/ask") and payload["message"].startswith("Porque"):
                assert payload["capability"] is None
                self.json({"state":"INCONCLUSIVO", "message":"Qual destas opções?", "capability":"authorization.diagnose",
                           "option_field":"user", "options":["Ana Dentro (#2)", "Ana Fora (#3)"]})
            elif self.path.endswith("/ask") and payload["capability"] == "authorization.diagnose":
                if "user" in payload["params"]:
                    assert payload["params"] == {"user":"Ana Fora (#3)"}
                    self.json({"state":"INCONCLUSIVO", "message":"Indique os dados necessários.",
                               "capability":"authorization.diagnose", "fields":["menu"]})
                else:
                    assert payload["params"] == {"menu":"Agenda"}
                    self.json({"state":"VALIDADO", "message":"Resposta final", "lines":[[{"label":"Pessoas", "value":"Ana Fora"}]]})
            elif self.path.endswith("/ask"):
                assert payload["params"]["name"] == "Crianças"
                self.json({"state":"AGUARDANDO_CONFIRMACAO", "message":"Confirme a operação",
                           "evidence":[{"name":"Crianças"}], "confirmation":"fictitious"})
            elif self.path.endswith("/settings"):
                saved_settings.update(payload)
                self.json({"state":"VALIDADO", "message":"Configuração do Adam atualizada."})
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
    if binary:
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
        service = Service(driver_binary) if driver_binary else Service()
        driver = webdriver.Chrome(service=service, options=settings)
        driver.set_window_size(*size)
        # Reconhecimento de voz fictício: o teste não usa microfone nem serviços externos.
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": """
            window.SpeechRecognition = class extends EventTarget {
              start() { window.voice = this; this.calls = []; }
              stop() { this.calls.push("stop"); this.dispatchEvent(new Event("end")); }
              abort() { this.calls.push("abort"); this.dispatchEvent(new Event("end")); }
              say(...texts) { this.dispatchEvent(Object.assign(new Event("result"), {results: texts.map(transcript => [{transcript}])})); }
              fail(error) { this.dispatchEvent(Object.assign(new Event("error"), {error})); this.dispatchEvent(new Event("end")); }
            };"""})
        driver.get(f"http://127.0.0.1:{http.server_port}")
        wait = WebDriverWait(driver, 30)
        wait.until(lambda d: d.find_element(By.CSS_SELECTOR, ".adam-toggle").is_displayed())
        driver.find_element(By.CSS_SELECTOR, ".adam-toggle").click()
        wait.until(lambda d: d.find_element(By.CSS_SELECTOR, ".adam-panel").is_displayed())
        assert driver.execute_script("const p=document.querySelector(\".adam-panel\");const r=p.getBoundingClientRect();const mobile=innerWidth<601;return r.width <= (mobile ? innerWidth-23 : 420) && r.height <= (mobile ? 700 : 620) && getComputedStyle(document.querySelector(\".adam-thread\")).overflowY === \"auto\" && getComputedStyle(document.querySelector(\".adam-thread\")).scrollbarWidth === \"none\"")
        assert not driver.find_elements(By.CSS_SELECTOR, "#adam-widget .adam-settings")
        assert driver.find_element(By.CSS_SELECTOR, "#adam-settings-card .adam-settings").is_displayed()
        assert driver.find_element(By.CSS_SELECTOR, ".adam-message").is_displayed()
        assert not driver.find_element(By.CSS_SELECTOR, ".adam-capabilities button").is_displayed()
        driver.find_element(By.CSS_SELECTOR, ".adam-picker summary").click()
        search = driver.find_element(By.CSS_SELECTOR, ".adam-search")
        search.send_keys("diagnosticar colaborador")
        wait.until(lambda d: d.find_element(By.CSS_SELECTOR, ".adam-capabilities button").text == "Diagnosticar colaborador")
        driver.find_element(By.CSS_SELECTOR, ".adam-capabilities button").click()
        collaborator = wait.until(lambda d: d.find_element(By.CSS_SELECTOR, ".adam-fields select[name=user]"))
        assert [option.text for option in collaborator.find_elements(By.TAG_NAME, "option")] == [
            "Escolha um colaborador", "Ana Silva (#12)",
        ]
        assert collaborator.find_elements(By.TAG_NAME, "option")[1].get_attribute("value") == "#12"
        driver.find_element(By.CSS_SELECTOR, ".adam-reset").click()
        driver.find_element(By.CSS_SELECTOR, ".adam-picker summary").click()
        search.clear()
        search = driver.find_element(By.CSS_SELECTOR, ".adam-search")
        search.send_keys("criar departamento")
        assert len(driver.find_elements(By.CSS_SELECTOR, ".adam-capabilities button")) == 1
        driver.find_element(By.CSS_SELECTOR, ".adam-capabilities button").click()
        wait.until(lambda d: len(d.find_elements(By.CSS_SELECTOR, ".adam-log > .adam-turn")) == 3)
        turns = driver.find_elements(By.CSS_SELECTOR, ".adam-log > .adam-turn")
        assert "Olá! Em que posso ajudar?" in turns[0].text
        assert "adam-user-turn" in turns[1].get_attribute("class").split()
        assert turns[1].text.strip() == "Criar departamento"
        assert turns[2].text.startswith("Preencha os dados para Criar departamento.")
        assert not driver.find_element(By.CSS_SELECTOR, ".adam-picker").get_attribute("open")
        driver.find_element(By.CSS_SELECTOR, ".adam-fields input").send_keys("Crianças")
        driver.find_element(By.CSS_SELECTOR, ".adam-panel button[type=submit]").click()
        wait.until(lambda d: "Confirme a operação" in d.find_element(By.CSS_SELECTOR, ".adam-log").text)
        assert not driver.find_elements(By.CSS_SELECTOR, ".adam-log details")
        assert driver.find_element(By.CSS_SELECTOR, ".adam-log .adam-evidence-lines").is_displayed()
        if size[0] < 500:
            assert driver.execute_script("return window.innerWidth") == size[0]
            assert driver.execute_script("const r=document.querySelector('.adam-panel').getBoundingClientRect();return r.left >= 0 && r.right <= innerWidth")
            assert driver.execute_script("const r=document.querySelector('.adam-toggle').getBoundingClientRect();return r.left >= 0 && r.right <= innerWidth")
        if os.getenv("ADAM_SCREENSHOT_DIR"):
            target = Path(os.environ["ADAM_SCREENSHOT_DIR"])
            driver.save_screenshot(str(target / f"adam-{size[0]}.png"))
        cancel = driver.find_element(By.XPATH, "//button[text()='Cancelar']")
        driver.execute_script("const thread=document.querySelector('.adam-thread');thread.style.scrollBehavior='auto';arguments[0].scrollIntoView({block:'end',inline:'nearest'});", cancel)
        wait.until(lambda d: d.execute_script("const e=arguments[0].getBoundingClientRect(),t=document.querySelector('.adam-thread').getBoundingClientRect();return e.top>=t.top&&e.bottom<=t.bottom", cancel))
        cancel.click()
        wait.until(lambda d: "Operação cancelada" in d.find_element(By.CSS_SELECTOR, ".adam-log").text)
        assert not driver.find_elements(By.XPATH, "//button[text()='Confirmar']")
        driver.find_element(By.CSS_SELECTOR, ".adam-reset").click()
        driver.find_element(By.CSS_SELECTOR, ".adam-picker summary").click()
        search = driver.find_element(By.CSS_SELECTOR, ".adam-search")
        search.clear()
        search.send_keys("criar departamento")
        driver.find_element(By.CSS_SELECTOR, ".adam-capabilities button").click()
        wait.until(lambda d: d.find_element(By.CSS_SELECTOR, ".adam-fields input"))
        driver.find_element(By.CSS_SELECTOR, ".adam-fields input").send_keys("Crianças")
        driver.find_element(By.CSS_SELECTOR, ".adam-panel button[type=submit]").click()
        wait.until(lambda d: d.find_element(By.XPATH, "//button[text()='Confirmar']").is_displayed())
        driver.find_element(By.XPATH, "//button[text()='Confirmar']").click()
        wait.until(lambda d: "Configuração criada" in d.find_element(By.CSS_SELECTOR, ".adam-log").text)
        assert not driver.find_elements(By.XPATH, "//button[text()='Confirmar']")
        assert resets and all(item["capability"] is None and item["params"] == {} for item in resets)
        assert "Pedido abandonado." not in driver.find_element(By.CSS_SELECTOR, ".adam-log").text
        # Frase livre: escolher uma opção continua o pedido e só se pede o campo que falta.
        driver.find_element(By.CSS_SELECTOR, ".adam-message").send_keys("Porque é que a Ana não consegue ver?")
        driver.find_element(By.CSS_SELECTOR, ".adam-panel button[type=submit]").click()
        choice = wait.until(lambda d: d.find_element(By.XPATH, "//button[text()='Ana Fora (#3)']"))
        driver.execute_script("arguments[0].click()", choice)
        menu = wait.until(lambda d: d.find_element(By.CSS_SELECTOR, ".adam-fields input[name=menu]"))
        assert not driver.find_elements(By.CSS_SELECTOR, ".adam-fields [name=user]")
        assert not driver.find_elements(By.XPATH, "//button[text()='Ana Dentro (#2)']")
        menu.send_keys("Agenda")
        driver.find_element(By.CSS_SELECTOR, ".adam-panel button[type=submit]").click()
        wait.until(lambda d: "Resposta final" in d.find_element(By.CSS_SELECTOR, ".adam-log").text)
        assert "Pessoas: Ana Fora" in driver.find_element(By.CSS_SELECTOR, ".adam-log").text
        # Sugestão da IA: escolher reenvia a frase original e as opções desaparecem.
        driver.find_element(By.CSS_SELECTOR, ".adam-message").send_keys("Tira a Ana")
        driver.find_element(By.CSS_SELECTOR, ".adam-panel button[type=submit]").click()
        suggestion = wait.until(lambda d: d.find_element(By.XPATH, "//button[text()='Sugestão da IA']"))
        assert suggestion.find_element(By.XPATH, "../button[text()='Ver ações disponíveis']")
        driver.execute_script("arguments[0].click()", suggestion)
        wait.until(lambda d: "Sugestão aceite" in d.find_element(By.CSS_SELECTOR, ".adam-log").text)
        assert not driver.find_elements(By.XPATH, "//button[text()='Sugestão da IA']")
        # Duas perguntas na mesma frase: cada resposta tem a sua entrada na conversa.
        driver.find_element(By.CSS_SELECTOR, ".adam-message").send_keys("Quem lidera e quantos são?")
        driver.find_element(By.CSS_SELECTOR, ".adam-panel button[type=submit]").click()
        wait.until(lambda d: [turn.text for turn in d.find_elements(By.CSS_SELECTOR, ".adam-log > .adam-turn")[-2:]] == ["Primeira resposta", "Segunda resposta\nO motivo\nPerfil: <b>Leitura</b>."])
        # Passos numerados, com o texto do servidor sempre como texto.
        assert len(driver.find_elements(By.CSS_SELECTOR, ".adam-steps ol > li")) == 1
        driver.find_element(By.CSS_SELECTOR, ".adam-close").click()
        assert not driver.find_element(By.CSS_SELECTOR, ".adam-panel").is_displayed()
        card = driver.find_element(By.ID, "adam-settings-card")
        card.find_element(By.NAME, "execution").click()
        card.find_element(By.NAME, "preventive").click()
        card.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
        wait.until(lambda d: "Configuração do Adam atualizada." in card.find_element(By.CSS_SELECTOR, ".adam-settings-status").text)
        assert saved_settings == {"enabled":True, "execution":True, "preventive":True, "voice":False, "fill_records":False}
        card.find_element(By.NAME, "enabled").click()
        card.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
        wait.until(lambda d: not d.find_element(By.CSS_SELECTOR, ".adam-toggle").is_displayed())
        assert card.is_displayed()
        card.find_element(By.NAME, "enabled").click()
        card.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
        wait.until(lambda d: d.find_element(By.CSS_SELECTOR, ".adam-toggle").is_displayed())
        # Voz: só aparece depois de ativada na entidade; escreve ao vivo e nunca envia sozinha.
        microphone = driver.find_element(By.CSS_SELECTOR, ".adam-voice")
        assert microphone.get_attribute("hidden")
        card.find_element(By.NAME, "voice").click()
        card.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
        wait.until(lambda d: not microphone.get_attribute("hidden"))
        driver.find_element(By.CSS_SELECTOR, ".adam-toggle").click()
        driver.find_element(By.CSS_SELECTOR, ".adam-reset").click()
        field = driver.find_element(By.CSS_SELECTOR, ".adam-message")
        note = driver.find_element(By.CSS_SELECTOR, ".adam-voice-note")
        assert "pode enviar o áudio" in note.text
        microphone.click()
        assert microphone.get_attribute("aria-pressed") == "true" and note.text == "A ouvir…"
        assert driver.execute_script("return voice.interimResults && /^pt/i.test(voice.lang)")
        driver.execute_script("voice.say('Quem')")
        assert field.get_attribute("value") == "Quem"
        driver.execute_script("voice.say('Quem lidera', ' e quantos são')")
        assert field.get_attribute("value") == "Quem lidera e quantos são"
        if os.getenv("ADAM_SCREENSHOT_DIR"):
            driver.save_screenshot(str(Path(os.environ["ADAM_SCREENSHOT_DIR"]) / f"adam-voz-{size[0]}.png"))
        microphone.click()
        assert microphone.get_attribute("aria-pressed") == "false"
        assert len(driver.find_elements(By.CSS_SELECTOR, ".adam-log > .adam-turn")) == 1
        # Falar outra vez continua o texto; enviar corta a escuta e o resto da fala não volta ao campo.
        microphone.click()
        driver.execute_script("voice.say('hoje')")
        assert field.get_attribute("value") == "Quem lidera e quantos são hoje"
        driver.find_element(By.CSS_SELECTOR, ".adam-panel button[type=submit]").click()
        wait.until(lambda d: "Segunda resposta" in d.find_element(By.CSS_SELECTOR, ".adam-log").text)
        driver.execute_script("voice.say('tarde demais')")
        assert field.get_attribute("value") == "" and driver.execute_script("return voice.calls") == ["abort"]
        microphone.click()
        driver.execute_script("voice.fail('not-allowed')")
        assert note.text.startswith("Sem acesso ao microfone.")
        microphone.click()
        driver.find_element(By.CSS_SELECTOR, ".adam-close").click()
        assert driver.execute_script("return voice.calls") == ["abort"]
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
