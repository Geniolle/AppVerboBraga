from appgenesis.services.process_settings import additional_field_service as svc


def test_group_rule_repeats_all_fields_under_one_header():
    menu_config = {"process_quantity_fields": []}

    svc._sync_multiply_group_rule_v1(
        menu_config, "agregado", "Agregado", ["custom_nome", "custom_data"], True, "custom_dados"
    )

    rule = menu_config["process_quantity_fields"][0]
    assert rule["key"] == "mult_agregado"
    assert rule["mode"] == "multiply"
    assert rule["repeated_field_keys"] == ["custom_nome", "custom_data"]
    assert rule["header_key"] == "custom_dados"
    assert rule["max_items"] == svc.MULTIPLY_FREE_MAX_ITEMS_V1 == 10
    assert rule["quantity_field_key"] == ""


def test_group_rule_replaces_previous_rule_with_same_key_and_keeps_count_rules():
    menu_config = {
        "process_quantity_fields": [
            {"key": "qty_filhos", "mode": "count", "quantity_field_key": "custom_n"},
            {"key": "mult_agregado", "mode": "multiply", "repeated_field_keys": ["custom_old"]},
        ]
    }

    svc._sync_multiply_group_rule_v1(menu_config, "agregado", "Agregado", ["custom_nome"], True, "custom_dados")

    keys = [rule["key"] for rule in menu_config["process_quantity_fields"]]
    assert keys == ["qty_filhos", "mult_agregado"]
    assert menu_config["process_quantity_fields"][1]["repeated_field_keys"] == ["custom_nome"]


def test_disabled_group_removes_rule():
    menu_config = {"process_quantity_fields": [{"key": "mult_agregado", "mode": "multiply"}]}

    svc._sync_multiply_group_rule_v1(menu_config, "agregado", "Agregado", ["custom_nome"], False, "custom_dados")

    assert menu_config["process_quantity_fields"] == []


def test_single_field_wrapper_still_creates_one_field_group():
    menu_config = {"process_quantity_fields": []}

    svc._sync_multiply_quantity_rule_v1(
        menu_config, {"key": "custom_ocupacao", "label": "Ocupação"}, True, "custom_agenda"
    )

    rule = menu_config["process_quantity_fields"][0]
    assert rule["key"] == "mult_custom_ocupacao"
    assert rule["repeated_field_keys"] == ["custom_ocupacao"]


def test_validate_group_rejects_empty_duplicate_and_mixed_headers():
    header_map = {"custom_a": "custom_h1", "custom_b": "custom_h1", "custom_c": "custom_h2"}

    assert svc.validate_multiply_group_v1([], header_map) != ""
    assert svc.validate_multiply_group_v1(["custom_a", "custom_a"], header_map) != ""
    assert svc.validate_multiply_group_v1(["custom_a", "custom_c"], header_map) != ""
    assert svc.validate_multiply_group_v1(["custom_a", "custom_b"], header_map) == ""


def _layout_group_menu():
    from test_process_fields_config_persistence_isolation_v1 import _build_session_factory, _seed_menu

    session_factory = _build_session_factory()
    _seed_menu(
        session_factory,
        menu_key="sessoes",
        entity_id=2,
        menu_config={
            "additional_fields": [
                {"key": "custom_h", "label": "H", "field_type": "header", "is_required": False},
                {"key": "custom_a", "label": "A", "field_type": "text", "is_required": False},
                {"key": "custom_b", "label": "B", "field_type": "text", "is_required": False, "occupation": "multiply"},
                {"key": "custom_c", "label": "C", "field_type": "text", "is_required": False, "occupation": "multiply"},
                {"key": "custom_d", "label": "D", "field_type": "text", "is_required": False},
            ],
            "process_visible_fields": ["custom_h", "custom_a", "custom_b", "custom_c", "custom_d"],
            "process_visible_field_rows": [
                {"field_key": "custom_a", "header_key": "custom_h"},
                {"field_key": "custom_b", "header_key": "custom_h"},
                {"field_key": "custom_c", "header_key": ""},
                {"field_key": "custom_d", "header_key": "custom_h"},
            ],
        },
    )
    return session_factory


def _group_rule(session_factory, field_key):
    import json as _json

    from sqlalchemy import select

    from appgenesis.models import SidebarMenuSetting

    session = session_factory()
    row = session.execute(select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == "sessoes")).scalar_one()
    config = _json.loads(row.menu_config)
    session.close()
    return [r for r in config.get("process_quantity_fields", []) if r.get("key") == "mult_" + field_key]


def test_layout_multiply_saves_group_of_same_header_fields():
    from appgenesis.services.process_settings.additional_field_service import (
        update_sidebar_menu_additional_field_layout_v1,
    )

    session_factory = _layout_group_menu()
    session = session_factory()
    ok, error = update_sidebar_menu_additional_field_layout_v1(
        session=session,
        menu_key="sessoes",
        field_key="custom_a",
        layout={"occupation": "multiply", "multiply_group_fields": ["custom_b"]},
    )
    session.close()

    assert ok is True and error == ""
    rules = _group_rule(session_factory, "custom_a")
    assert len(rules) == 1
    assert rules[0]["repeated_field_keys"] == ["custom_a", "custom_b"]
    assert rules[0]["header_key"] == "custom_h"


def test_layout_multiply_rejects_group_with_other_header():
    from appgenesis.services.process_settings.additional_field_service import (
        update_sidebar_menu_additional_field_layout_v1,
    )

    session_factory = _layout_group_menu()
    session = session_factory()
    ok, error = update_sidebar_menu_additional_field_layout_v1(
        session=session,
        menu_key="sessoes",
        field_key="custom_a",
        layout={"occupation": "multiply", "multiply_group_fields": ["custom_c"]},
    )
    session.close()

    assert ok is False
    assert "mesmo cabeçalho" in error


def test_layout_multiply_rejects_group_field_without_multiply_occupation():
    from appgenesis.services.process_settings.additional_field_service import (
        update_sidebar_menu_additional_field_layout_v1,
    )

    session_factory = _layout_group_menu()
    session = session_factory()
    ok, error = update_sidebar_menu_additional_field_layout_v1(
        session=session,
        menu_key="sessoes",
        field_key="custom_a",
        layout={"occupation": "multiply", "multiply_group_fields": ["custom_d"]},
    )
    session.close()

    assert ok is False
    assert "Multiplicar" in error
    assert _group_rule(session_factory, "custom_a") == []


def test_bloco_multiplicar_segue_grupo_dos_campos_repetidos():
    # Dono (1.o campo repetido) fora do grupo nao pode deixar o bloco aberto quando o grupo esta fechado.
    from pathlib import Path

    js = Path("static/js/new_user/05_dynamic_process_quantity.js").read_text(encoding="utf-8")
    body = js.split("function appendQuantityBlockInGroupV1", 1)[1].split("\nfunction ", 1)[0]
    assert "rule.repeatedFieldKeys" in body
    assert ".find((meta) => meta.fieldGroup)" in body
