from __future__ import annotations

from appgenesis.admin_subprocesses.registry import MENU_CONFIG
from appgenesis.admin_subprocesses.service import build_admin_subprocess_state


def test_menu_state_resolves_dynamic_fields_from_sessoes_process():
    settings = [{
        "key": "sessoes",
        "process_visible_field_rows": [
            {"field_key": "custom_nome_no_menu_lateral", "header_key": "custom_menu", "display_order": 1},
        ],
        "additional_fields": [
            {"key": "custom_menu", "label": "Menu", "field_type": "header"},
            {"key": "custom_nome_no_menu_lateral", "label": "Nome no menu lateral", "field_type": "text"},
        ],
    }]
    state = build_admin_subprocess_state(
        config=MENU_CONFIG,
        rows=[],
        edit_key="",
        menu_key="sessoes",
        return_url="/x",
        sidebar_menu_settings=settings,
    )
    assert [f["key"] for f in state.resolved_dynamic_fields] == ["custom_nome_no_menu_lateral"]
