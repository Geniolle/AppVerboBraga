"""Nome do menu editavel na aba Sessao do editor de menu."""

import inspect
from pathlib import Path

from appgenesis.routes.profile.process_settings import field_handlers

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "new_user.html"


def test_sessao_form_has_menu_label_input():
    html = TEMPLATE.read_text(encoding="utf-8")
    start = html.index('action="/settings/menu/session"')
    end = html.index("</form>", start)
    form = html[start:end]
    assert 'name="menu_label"' in form
    assert 'value="{{ settings_edit_data.label }}"' in form
    assert 'name="section_key"' in form


def test_session_handler_accepts_menu_label():
    params = inspect.signature(field_handlers.edit_sidebar_menu_session_handler).parameters
    assert "menu_label" in params
    assert params["menu_label"].default.default == ""
