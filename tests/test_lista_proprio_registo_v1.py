# Lista "do proprio registo": opcao = valor gravado do proprio utilizador (nunca de outras pessoas).
from appgenesis.services.profile import normalize_process_list_source_type_v1, resolve_field_list_options_v1


def _field(source_key="custom_nome_do_conjuge"):
    return {
        "key": "custom_ligacao_de_escala",
        "field_type": "list",
        "list_source_type": "own_record",
        "automatic_source_field_key": source_key,
    }


def test_tipo_own_record_e_aceite():
    assert normalize_process_list_source_type_v1("own_record") == "own_record"


def test_opcao_e_o_valor_do_proprio_utilizador():
    options = resolve_field_list_options_v1(
        current_menu_key="meu_perfil",
        field_definition=_field(),
        sidebar_menu_settings=[],
        own_record_values={"custom_nome_do_conjuge": "Ana Silva", "custom_outro": "X"},
    )
    assert options == [{"value": "Ana Silva", "label": "Ana Silva", "status": "active"}]


def test_sem_valor_nao_ha_opcoes():
    assert resolve_field_list_options_v1(
        current_menu_key="meu_perfil",
        field_definition=_field(),
        sidebar_menu_settings=[],
        own_record_values={"custom_nome_do_conjuge": "  "},
    ) == []
    assert resolve_field_list_options_v1(
        current_menu_key="meu_perfil",
        field_definition=_field(),
        sidebar_menu_settings=[],
        own_record_values=None,
    ) == []
