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
