"""Icone do menu lateral para o processo app_reporte (Reporte Infantil)."""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
DEFAULT_PATH_START = 'd="M4 8h4V4H4v4zm6 12'


def _render(icon_key: str) -> str:
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)))
    template = env.from_string(
        '{% from "macros/sidebar_icons.html" import sidebar_icon %}{{ sidebar_icon(key) }}'
    )
    return template.render(key=icon_key)


def test_app_reporte_has_own_icon():
    html = _render("app_reporte")
    assert "sidebar-icon-svg" in html
    assert DEFAULT_PATH_START not in html


def test_other_menu_keeps_default_icon():
    assert DEFAULT_PATH_START in _render("menu_inexistente")
