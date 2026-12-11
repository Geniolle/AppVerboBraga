"""Exibir na lista: colunas da lista vem da Configuracao dos campos (docs/specs/exibir-na-lista-v1.md)."""

import json
from pathlib import Path

from sqlalchemy import select

from appgenesis.models import SidebarMenuSetting
from appgenesis.services.process_settings.additional_field_service import (
    update_sidebar_menu_additional_field_layout_v1,
)

ROOT = Path(__file__).resolve().parents[1]

FIELDS = [
    {"key": "custom_contactos", "label": "Contactos", "field_type": "header"},
    {"key": "custom_nome", "label": "Nome", "field_type": "text"},
    {"key": "custom_email", "label": "Email", "field_type": "email"},
    {"key": "custom_telefone", "label": "Telefone", "field_type": "phone"},
]


def _menu(list_config=None):
    from test_process_fields_config_persistence_isolation_v1 import _build_session_factory, _seed_menu

    config = {
        "additional_fields": FIELDS,
        "process_layout": "list",
        "process_visible_fields": ["custom_contactos", "custom_nome", "custom_email", "custom_telefone"],
        "process_visible_field_rows": [
            {"field_key": key, "header_key": "custom_contactos"}
            for key in ("custom_nome", "custom_email", "custom_telefone")
        ],
    }
    if list_config is not None:
        config["process_list_config"] = list_config
    session_factory = _build_session_factory()
    _seed_menu(session_factory, menu_key="sessoes", entity_id=2, menu_config=config)
    return session_factory


def _config(session_factory):
    session = session_factory()
    row = session.execute(select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == "sessoes")).scalar_one()
    session.close()
    return json.loads(row.menu_config)


def _columns(session_factory):
    return [c["field_key"] for c in (_config(session_factory).get("process_list_config") or {}).get("columns") or []]


def _save(session_factory, field_key, layout):
    session = session_factory()
    result = update_sidebar_menu_additional_field_layout_v1(
        session=session, menu_key="sessoes", field_key=field_key, layout=layout
    )
    session.close()
    return result


def test_ligar_e_desligar_coluna_segue_ordem_dos_campos():
    session_factory = _menu({"layout": "list", "columns": [{"field_key": "custom_telefone", "source_kind": "field"}]})

    assert _save(session_factory, "custom_nome", {"list_column": True}) == (True, "")
    assert _columns(session_factory) == ["custom_nome", "custom_telefone"]

    assert _save(session_factory, "custom_email", {"list_column": True}) == (True, "")
    assert _columns(session_factory) == ["custom_nome", "custom_email", "custom_telefone"]

    assert _save(session_factory, "custom_telefone", {"list_column": False}) == (True, "")
    assert _columns(session_factory) == ["custom_nome", "custom_email"]


def test_menu_sem_colunas_parte_do_padrao_e_nao_muda_sem_alteracao():
    session_factory = _menu()

    # Padrao = primeiro campo: gravar com o mesmo valor nao cria colunas.
    assert _save(session_factory, "custom_nome", {"list_column": True}) == (True, "")
    assert "process_list_config" not in _config(session_factory)

    assert _save(session_factory, "custom_email", {"list_column": True}) == (True, "")
    assert _columns(session_factory) == ["custom_nome", "custom_email"]


def test_sem_a_chave_no_layout_colunas_ficam():
    session_factory = _menu({"layout": "list", "columns": [{"field_key": "custom_email", "source_kind": "field"}]})
    assert _save(session_factory, "custom_email", {"occupation": "normal"}) == (True, "")
    assert _columns(session_factory) == ["custom_email"]


def test_editor_envia_e_mostra_exibir_na_lista():
    template = (ROOT / "templates/new_user.html").read_text(encoding="utf-8")
    assert 'name="layout_list_column"' in template
    js = (ROOT / "static/js/modules/process_fields_config_manager_v7.js").read_text(encoding="utf-8")
    assert "entry && entry.list_column" in js
    assert "listColumn: elements.listColumn" in js
    handler = (ROOT / "appgenesis/routes/profile/process_settings/field_handlers.py").read_text(encoding="utf-8")
    assert '"list_column": layout_list_column == "1"' in handler
    page = (ROOT / "appgenesis/routes/profile/page_handler.py").read_text(encoding="utf-8")
    assert '"list_column":' in page
