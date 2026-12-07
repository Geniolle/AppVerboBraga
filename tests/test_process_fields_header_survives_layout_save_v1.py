import json

from sqlalchemy import select

from appgenesis.menu_settings import update_sidebar_menu_process_fields
from appgenesis.models import SidebarMenuSetting
from appgenesis.services.process_settings.additional_field_service import (
    update_sidebar_menu_additional_field_layout_v1,
)
from tests.test_process_fields_config_persistence_isolation_v1 import (
    _build_session_factory,
    _seed_menu,
)


MENU_KEY = "sessoes"

ADDITIONAL_FIELDS = [
    {"key": "custom_sessao", "label": "Sessão", "field_type": "header", "is_required": False},
    {"key": "custom_menu", "label": "Menu", "field_type": "header", "is_required": False},
    {"key": "custom_departamentos", "label": "Departamentos", "field_type": "header", "is_required": False},
    {"key": "custom_nome_do_departamento", "label": "Nome do departamento", "field_type": "text", "is_required": True, "size": 150},
    {"key": "custom_descricao", "label": "Descrição", "field_type": "longtext", "is_required": False},
    {"key": "custom_nome_no_menu_lateral", "label": "Nome no menu lateral", "field_type": "text", "is_required": True, "size": 100},
    {"key": "custom_nome_da_sessao", "label": "Nome da sessão", "field_type": "text", "is_required": True, "size": 80},
]

FIELDS = [
    "custom_nome_do_departamento",
    "custom_descricao",
    "custom_nome_no_menu_lateral",
    "custom_nome_da_sessao",
]

LAYOUT = {"occupation": "normal", "row_size": "", "keep_order": False, "allow_negative": False, "auto_fill": ""}


def _load_rows(SessionLocal):
    session = SessionLocal()
    row = session.execute(
        select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == MENU_KEY)
    ).scalar_one()
    rows = json.loads(row.menu_config)["process_visible_field_rows"]
    session.close()
    return {item["field_key"]: item["header_key"] for item in rows}


def _save_process_fields(SessionLocal, headers):
    session = SessionLocal()
    ok, error = update_sidebar_menu_process_fields(
        session, MENU_KEY, visible_fields=FIELDS, visible_headers=headers
    )
    session.close()
    assert ok is True and error == ""


def _save_layout(SessionLocal, field_key):
    session = SessionLocal()
    ok, error = update_sidebar_menu_additional_field_layout_v1(
        session=session, menu_key=MENU_KEY, field_key=field_key, layout=LAYOUT
    )
    session.close()
    assert ok is True and error == ""


def _build_menu():
    SessionLocal = _build_session_factory()
    _seed_menu(SessionLocal, menu_key=MENU_KEY, entity_id=2, menu_config={"additional_fields": ADDITIONAL_FIELDS})
    return SessionLocal


def test_layout_save_keeps_header_chosen_in_configuration():
    SessionLocal = _build_menu()
    _save_process_fields(
        SessionLocal,
        ["custom_departamentos", "custom_departamentos", "custom_menu", "custom_sessao"],
    )

    _save_layout(SessionLocal, "custom_nome_no_menu_lateral")

    assert _load_rows(SessionLocal) == {
        "custom_nome_do_departamento": "custom_departamentos",
        "custom_descricao": "custom_departamentos",
        "custom_nome_no_menu_lateral": "custom_menu",
        "custom_nome_da_sessao": "custom_sessao",
    }


def test_layout_save_keeps_field_without_header_unassigned():
    SessionLocal = _build_menu()
    _save_process_fields(
        SessionLocal,
        ["custom_departamentos", "", "", ""],
    )

    _save_layout(SessionLocal, "custom_nome_da_sessao")

    assert _load_rows(SessionLocal) == {
        "custom_nome_do_departamento": "custom_departamentos",
        "custom_descricao": "",
        "custom_nome_no_menu_lateral": "",
        "custom_nome_da_sessao": "",
    }
