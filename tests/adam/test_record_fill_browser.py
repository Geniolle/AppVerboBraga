"""O Adam pergunta os campos e a página abre a criação preenchida. Corre com a app e a BD do CI (scripts/ci_seed_browser.py)."""
import urllib.request

import pytest

webdriver = pytest.importorskip("selenium.webdriver")
from selenium.common.exceptions import WebDriverException  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402
from selenium.webdriver.support import expected_conditions as EC  # noqa: E402
from selenium.webdriver.support.ui import WebDriverWait  # noqa: E402

from appgenesis.config.settings import settings  # noqa: E402

BASE = "http://127.0.0.1:8000"
SUMMARY = "Obrigado a todos! Quem quis eliminar o pecado? Noé e a arca. " * 12
FORM = "#dynamic-process-edit-form"


@pytest.fixture
def page():
    try:
        urllib.request.urlopen(f"{BASE}/health", timeout=3)
    except OSError:
        pytest.skip("A app não está a correr neste ambiente.")
    options = webdriver.ChromeOptions()
    for argument in ("--headless=new", "--window-size=1440,1200", "--disable-gpu", "--no-sandbox"):
        options.add_argument(argument)
    try:
        driver = webdriver.Chrome(options=options)
    except WebDriverException as exc:
        pytest.skip(f"Chrome indisponível: {exc}")
    yield driver
    _settings(driver, enabled=False, fill_records=False)
    driver.quit()


def _settings(driver, **values):
    return driver.execute_async_script(
        "const done = arguments[1]; fetch('/api/adam/settings', {method: 'POST', headers: {'Content-Type': 'application/json'},"
        " body: JSON.stringify(arguments[0])}).then(r => done(r.status), e => done(String(e)));", values)


def _value(driver, key):
    return driver.execute_script(
        "const el = document.querySelector(`[name='process_field__${arguments[0]}']`);"
        "return el.type === 'checkbox' ? el.checked : el.value;", key)


def test_the_form_opens_filled_and_only_guardar_saves(page):
    wait = WebDriverWait(page, 30)
    page.get(f"{BASE}/login")
    wait.until(EC.presence_of_element_located((By.NAME, "email"))).send_keys(settings.ADMIN_LOGIN_EMAIL)
    page.find_element(By.NAME, "password").send_keys(settings.ADMIN_LOGIN_PASSWORD)
    page.find_element(By.CSS_SELECTOR, "button[type='submit']").click()
    wait.until(EC.url_contains("/users/new"))
    assert _settings(page, enabled=True, fill_records=True) == 200
    page.get(f"{BASE}/users/new?menu=home")
    wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, ".adam-toggle"))).click()

    def asked(text):
        wait.until(lambda d: text in d.find_elements(By.CSS_SELECTOR, ".adam-assistant-turn")[-1].text
                   and not d.find_element(By.ID, "adam-widget").get_attribute("aria-busy"))

    def write(text):
        page.find_element(By.ID, "adam-message").send_keys(text)
        page.find_element(By.CSS_SELECTOR, ".adam-compose button[type='submit']").click()

    def choose(text):
        next(item for item in page.find_elements(By.CSS_SELECTOR, ".adam-question button") if item.text.startswith(text)).click()

    write("Quero lançar um reporte")
    asked("Data: que dia?")
    choose("Hoje")
    asked("Tipo: qual?")
    choose("Aula")
    asked("Sala: qual?")
    write("sala 9")
    asked("Essa opção não existe na lista")
    choose("Sala 2")
    asked("Quantidade: que número?")
    write("12")
    asked("Resumo da aula:")
    write(SUMMARY)
    asked("Informar incidente?")
    choose("Sim")

    wait.until(EC.url_contains("menu=reporte_ci"))
    wait.until(lambda d: d.find_element(By.CSS_SELECTOR, FORM).is_displayed() and _value(d, "custom_resumo"))
    assert "Noé" not in page.current_url and "sala" not in page.current_url.split("dynamic_process_section")[0].lower()
    assert _value(page, "custom_data") and _value(page, "custom_tipo") == "Aula" and _value(page, "custom_sala") == "Sala 2"
    assert _value(page, "custom_quantidade") == "12" and _value(page, "custom_resumo") == SUMMARY.strip()
    assert _value(page, "custom_incidente") is True and _value(page, "custom_responsavel")
    # O grupo do resumo abre, para a pessoa rever o texto.
    for key in ("custom_resumo", "custom_quantidade"):
        assert page.find_element(By.NAME, f"process_field__{key}").is_displayed(), key
    rows = "return document.querySelectorAll('tr[data-record-id]').length"
    assert page.execute_script(rows) == 0
    assert page.execute_script("return sessionStorage.getItem('adamFormDraftV1')") is None

    page.find_element(By.CSS_SELECTOR, f"{FORM} button[type='submit']").click()
    wait.until(lambda d: d.execute_script("return document.readyState") == "complete" and d.execute_script(rows) == 1)
    # O registo gravado tem os valores ditos ao Adam.
    page.execute_script("document.querySelector('tr[data-record-id] td').click()")
    wait.until(lambda d: d.find_element(By.CSS_SELECTOR, FORM).is_displayed() and _value(d, "custom_resumo") == SUMMARY.strip())
    assert _value(page, "custom_quantidade") == "12" and _value(page, "custom_sala") == "Sala 2"
