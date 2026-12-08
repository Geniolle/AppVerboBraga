from pathlib import Path

from appgenesis.services.process_settings import additional_field_service as svc

ROOT = Path(__file__).resolve().parents[1]
JS_DIR = ROOT / "static" / "js"


def _read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_sync_creates_multiply_unique_rule_for_the_field_itself():
    fields = [
        {
            "key": "departamento",
            "label": "Departamento",
            "field_type": "list",
            "is_process_condition": True,
            "condition_mode": "multiply_unique",
            "condition_target_key": "departamento",
            "automatic_source_field_key": "custom_departamentos",
        },
    ]
    fields.insert(0, {"key": "custom_agenda", "label": "Agenda", "field_type": "header"})
    menu_config = {"process_quantity_fields": []}

    svc._sync_condition_quantity_rules_v1(menu_config, fields, {})

    assert menu_config["process_quantity_fields"] == [
        {
            "key": "mult_departamento",
            "label": "Departamento",
            "mode": "multiply_unique",
            "quantity_field_key": "",
            "repeated_field_keys": ["departamento"],
            "header_key": "custom_agenda",
            "max_items": svc.CONDITION_RULE_MAX_ITEMS_V1,
            "item_label": "Departamento",
        }
    ]


def test_sync_padrao_creates_no_rule_and_removes_stale_rule():
    stale_rule = {"key": "mult_departamento", "mode": "multiply_unique", "repeated_field_keys": ["departamento"]}
    fields = [
        {"key": "departamento", "label": "Departamento", "field_type": "list", "is_process_condition": False},
    ]
    menu_config = {"process_quantity_fields": [stale_rule]}

    svc._sync_condition_quantity_rules_v1(menu_config, fields, {})

    assert menu_config["process_quantity_fields"] == []


def test_sync_ignores_non_list_fields():
    fields = [
        {
            "key": "nome",
            "label": "Nome",
            "field_type": "text",
            "is_process_condition": True,
            "condition_mode": "multiply_unique",
            "condition_target_key": "nome",
        },
    ]
    menu_config = {"process_quantity_fields": []}

    svc._sync_condition_quantity_rules_v1(menu_config, fields, {})

    assert menu_config["process_quantity_fields"] == []


def test_quantity_rule_normalizer_accepts_multiply_unique_mode():
    source = _read("appgenesis/routes/profile/handlers/profile_common.py")
    assert '"multiply_unique"' in source


def test_front_state_normalizes_multiply_unique_as_multiply_with_unique_flag():
    source = (JS_DIR / "new_user" / "01_state.js").read_text(encoding="utf-8")
    assert 'const unique = rawMode === "multiply_unique";' in source
    assert 'const mode = rawMode === "multiply" || unique ? "multiply" : "count";' in source


def test_front_multiply_unique_filters_used_options_and_hides_plus_when_full():
    source = (JS_DIR / "new_user" / "05_dynamic_process_quantity.js").read_text(encoding="utf-8")
    assert "function getUniqueMultiplyAvailableOptionsV1(" in source
    assert "!usedElsewhere.has(String(optionValue || \"\"))" in source
    assert "!(rule.unique && nextItems.length >= getMultiplyMaxItemsV1(rule, setting))" in source


def test_editor_has_condition_controls_and_hidden_round_trip():
    template = _read("templates/new_user.html")
    manager = _read("static/js/modules/process_additional_fields_manager_v3.js")
    for name in (
        "data-additional-field-editor-condition-mode",
    ):
        assert name in template
        assert name in manager
    assert 'createHiddenInput_v3("additional_field_condition_mode"' in manager


def test_condition_field_stays_in_layout_under_header_so_multiply_block_renders():
    fields = [
        {"key": "custom_agenda", "label": "Agenda", "field_type": "header"},
        {
            "key": "departamento",
            "label": "Departamento",
            "field_type": "list",
            "is_process_condition": True,
            "condition_mode": "multiply_unique",
            "condition_target_key": "departamento",
        },
    ]
    menu_config = {"process_quantity_fields": []}

    menu_config = svc._rebuild_menu_process_hierarchy_from_additional_fields_v1(menu_config, fields)

    assert "departamento" in menu_config["process_visible_fields"]
    rows = {row["field_key"]: row for row in menu_config["process_visible_field_rows"]}
    assert rows["departamento"]["header_key"] == "custom_agenda"


def test_condition_field_is_added_to_existing_layout_that_lacks_it():
    fields = [
        {"key": "custom_agenda", "label": "Agenda", "field_type": "header"},
        {"key": "custom_tipo", "label": "Tipo", "field_type": "list"},
        {
            "key": "custom_departamento",
            "label": "Departamento",
            "field_type": "list",
            "is_process_condition": True,
            "condition_mode": "multiply_unique",
            "condition_target_key": "custom_departamento",
        },
    ]
    menu_config = {
        "additional_fields": [
            {"key": "custom_agenda", "label": "Agenda", "field_type": "header"},
            {"key": "custom_tipo", "label": "Tipo", "field_type": "list"},
            {"key": "custom_departamento", "label": "Departamento", "field_type": "list"},
        ],
        "process_visible_fields": ["custom_agenda", "custom_tipo"],
        "process_visible_field_rows": [{"field_key": "custom_tipo", "header_key": "custom_agenda"}],
        "process_quantity_fields": [],
    }

    menu_config = svc._rebuild_menu_process_hierarchy_from_additional_fields_v1(menu_config, fields)

    rows = {row["field_key"]: row for row in menu_config["process_visible_field_rows"]}
    assert "custom_departamento" in menu_config["process_visible_fields"]
    assert rows["custom_departamento"]["header_key"] == "custom_agenda"


def test_condition_field_uses_preceding_header_even_if_saved_header_is_empty():
    fields = [
        {"key": "custom_agenda", "label": "Agenda", "field_type": "header"},
        {"key": "custom_tipo", "label": "Tipo", "field_type": "list"},
        {
            "key": "custom_departamento",
            "label": "Departamento",
            "field_type": "list",
            "is_process_condition": True,
            "condition_mode": "multiply_unique",
            "condition_target_key": "custom_departamento",
        },
    ]
    menu_config = {
        "additional_fields": [
            {"key": "custom_agenda", "label": "Agenda", "field_type": "header"},
            {"key": "custom_tipo", "label": "Tipo", "field_type": "list"},
            {"key": "custom_departamento", "label": "Departamento", "field_type": "list"},
        ],
        "process_visible_fields": ["custom_agenda", "custom_tipo", "custom_departamento"],
        "process_visible_field_rows": [
            {"field_key": "custom_tipo", "header_key": "custom_agenda"},
            {"field_key": "custom_departamento", "header_key": ""},
        ],
        "process_quantity_fields": [],
    }

    menu_config = svc._rebuild_menu_process_hierarchy_from_additional_fields_v1(menu_config, fields)

    rows = {row["field_key"]: row for row in menu_config["process_visible_field_rows"]}
    assert rows["custom_departamento"]["header_key"] == "custom_agenda"
