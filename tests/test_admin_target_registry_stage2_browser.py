import pytest
from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support.ui import Select

from appgenesis.config.settings import settings


####################################################################################
# (1) HELPERS
####################################################################################


def _build_chrome_driver_v1() -> webdriver.Chrome:
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1440,1200")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    return webdriver.Chrome(options=options)


def _build_driver_v1():
    try:
        return _build_chrome_driver_v1()
    except WebDriverException as exc:
        pytest.skip(f"Selenium Chrome indisponivel neste ambiente: {exc}")


def _login_admin_v1(driver: webdriver.Chrome, wait: WebDriverWait) -> None:
    admin_email = str(settings.ADMIN_LOGIN_EMAIL or "").strip()
    admin_password = str(settings.ADMIN_LOGIN_PASSWORD or "").strip()
    if not admin_email or not admin_password:
        pytest.skip("ADMIN_LOGIN_EMAIL / ADMIN_LOGIN_PASSWORD nao definidos.")

    driver.get("http://127.0.0.1:8000/login")
    wait.until(EC.presence_of_element_located((By.NAME, "email"))).send_keys(admin_email)
    driver.find_element(By.NAME, "password").send_keys(admin_password)
    driver.find_element(By.CSS_SELECTOR, "button[type='submit']").click()
    wait.until(EC.url_contains("/users/new"))


def _card_is_visible_v1(driver: webdriver.Chrome, card_id: str) -> bool:
    return bool(
        driver.execute_script(
            """
            const el = document.getElementById(arguments[0]);
            if (!el) return false;
            return window.getComputedStyle(el).display !== "none";
            """,
            card_id,
        )
    )


def _active_sidebar_menu_keys_v1(driver: webdriver.Chrome) -> list[str]:
    return driver.execute_script(
        """
        return Array.from(document.querySelectorAll(".menu-item.active"))
          .map((element) => String(element.getAttribute("data-menu") || "").trim().toLowerCase())
          .filter(Boolean);
        """
    )


def _active_submenu_labels_v1(driver: webdriver.Chrome) -> list[str]:
    return [
        element.text.strip()
        for element in driver.find_elements(By.CSS_SELECTOR, ".submenu-item.active")
        if element.text.strip()
    ]


def _browser_console_errors_v1(driver: webdriver.Chrome) -> list[dict]:
    return [
        entry
        for entry in driver.get_log("browser")
        if str(entry.get("level") or "").upper() == "SEVERE"
        and "favicon.ico" not in str(entry.get("message") or "")
    ]


####################################################################################
# (2) STAGE 2 URL VALIDATION
####################################################################################


@pytest.mark.parametrize(
    ("url", "expected_sidebar_menu", "expected_visible_card", "expected_submenu"),
    [
        ("/users/new", "home", "home-summary-card", None),
        ("/users/new?menu=administrativo&admin_tab=entidade", "administrativo", "recent-entities-card", "Entidade"),
        ("/users/new?menu=administrativo&admin_tab=utilizador", "administrativo", "admin-users-created-card", "Utilizador"),
        ("/users/new?menu=sessoes&admin_tab=sessoes", "sessoes", "admin-sidebar-sections-card-active", "Sessões"),
        (
            "/users/new?menu=sessoes&admin_tab=contas&target=menu-subprocess-card-active#menu-subprocess-card-active",
            "sessoes",
            "menu-subprocess-card-active",
            "Menu",
        ),
        # Perfil de autorizacao deixou de ser menu proprio: e uma aba de Administrativo.
        ("/users/new?menu=administrativo&admin_tab=perfil_de_autorizacao", "administrativo", "auth-profile-active-card", None),  # a aba pode ficar no menu "Mais"
    ],
)
def test_stage2_admin_target_registry_browser_routes_keep_runtime_behavior(
    url: str,
    expected_sidebar_menu: str,
    expected_visible_card: str,
    expected_submenu: str | None,
) -> None:
    driver = _build_driver_v1()
    wait = WebDriverWait(driver, 30)

    try:
        _login_admin_v1(driver, wait)
        driver.get(f"http://127.0.0.1:8000{url}")
        wait.until(lambda drv: drv.execute_script("return document.readyState") == "complete")
        wait.until(lambda drv: expected_sidebar_menu in _active_sidebar_menu_keys_v1(drv))
        wait.until(lambda drv: _card_is_visible_v1(drv, expected_visible_card))

        assert expected_sidebar_menu in _active_sidebar_menu_keys_v1(driver)
        assert _card_is_visible_v1(driver, expected_visible_card)

        if expected_submenu:
            wait.until(lambda drv: expected_submenu in _active_submenu_labels_v1(drv))
            assert expected_submenu in _active_submenu_labels_v1(driver)

        assert not _browser_console_errors_v1(driver), _browser_console_errors_v1(driver)
    finally:
        driver.quit()


def test_profile_organization_save_and_cancel():
    if settings.ADMIN_LOGIN_EMAIL != "ci.admin@ci.test":
        pytest.skip("Criação de perfil reservada à base descartável do CI.")
    from uuid import uuid4

    url = ("http://127.0.0.1:8000/users/new?menu=administrativo"
           "&admin_tab=funcoes_administrativas&target=funcoes-administrativas-card")
    key = "qa" + uuid4().hex[:12]
    with _build_chrome_driver_v1() as driver:
        wait = WebDriverWait(driver, 30)
        _login_admin_v1(driver, wait)

        def field(name):
            return driver.find_element(By.NAME, "functions_" + name)

        def click(action):
            button = field("label").find_element(By.XPATH, f"ancestor::form//button[{action}]")
            button.click()

        def check_field_order():
            form = field("label").find_element(By.XPATH, "ancestor::form")
            add = form.find_element(By.CSS_SELECTOR, "[data-hidden-rules-add]")
            for name in ("entity_number_display", "visibility_scope_mode"):
                rect = form.find_element(By.CSS_SELECTOR, f"[name='functions_{name}']:not([type=hidden])").rect
                assert rect["y"] + rect["height"] <= add.rect["y"]

        driver.get(url)
        driver.execute_script("arguments[0].closest('details').open = true", field("label"))
        check_field_order()
        field("label").send_keys(key)
        Select(field("status")).select_by_value("inativo")
        Select(field("authorization_profiles")).select_by_value("__all__")
        selected = {}
        for name in ("department_id", "role_id"):
            option = next(o for o in Select(field(name)).options if o.get_attribute("value"))
            selected[name] = option.get_attribute("value")
            option.click()
        original = field("label")
        click("@type='submit'")
        wait.until(EC.staleness_of(original))
        edit_url = url + "&functions_edit_key=" + key
        driver.get(edit_url)
        assert field("label").get_attribute("value") == key
        check_field_order()
        driver.set_window_size(390, 844)
        check_field_order()
        driver.set_window_size(1440, 1200)
        for name, value in selected.items():
            assert field(name).get_attribute("value") == value
        Select(field("role_id")).select_by_value("")
        click("@data-appgenesis-cancel")
        wait.until(lambda d: "functions_edit_key" not in d.current_url)
        driver.get(edit_url)
        assert field("role_id").get_attribute("value") == selected["role_id"]
        Select(field("role_id")).select_by_visible_text("Sem restrição CI")
        original = field("label")
        click("@type='submit'")
        wait.until(EC.staleness_of(original))
        driver.get(edit_url)
        assert Select(field("role_id")).first_selected_option.text == "Sem restrição CI"
        assert field("department_id").get_attribute("value") == selected["department_id"]
