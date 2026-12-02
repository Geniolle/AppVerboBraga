"""Objeto de autorizacao: campos do processo de cada Cabecalho (aba)."""

from appgenesis.services.profile import resolve_auth_object_options_v1

SETTINGS = [{
    "key": "agenda",
    "process_field_options": [
        {"key": "custom_data", "label": "Data"},
        {"key": "custom_hora", "label": "Hora"},
        {"key": "custom_nome", "label": "Nome"},
        {"key": "custom_cab", "label": "Cabeçalho X", "field_type": "header"},
    ],
    "process_visible_field_rows": [
        {"field_key": "custom_data", "header_key": "custom_a"},
        {"field_key": "custom_hora", "header_key": "custom_a"},
        {"field_key": "custom_nome", "header_key": "custom_b"},
    ],
}]


def test_todos_cabecalhos_lists_all_fields_of_the_menu():
    options, groups = resolve_auth_object_options_v1(SETTINGS, ["agenda:todos"])
    assert [k for k, _ in options] == ["agenda.custom_data", "agenda.custom_hora", "agenda.custom_nome"]
    assert ("agenda.custom_nome", "agenda:todos") in groups
    assert options[0][1] == "Data (agenda)"


def test_one_header_lists_only_its_fields():
    options, _ = resolve_auth_object_options_v1(SETTINGS, ["agenda:custom_a"])
    assert [k for k, _ in options] == ["agenda.custom_data", "agenda.custom_hora"]
