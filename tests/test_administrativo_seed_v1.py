from appgenesis.services.administrativo_seed_v1 import (
    ADMINISTRATIVO_SEED_HEADERS_V1,
    apply_administrativo_seed_v1,
)
from appgenesis.services.process_tabs import resolve_process_tabs_v1


def test_seed_adds_headers_and_config_once():
    once = apply_administrativo_seed_v1({})
    keys = [field["key"] for field in once["additional_fields"]]
    assert keys == [key for key, _label in ADMINISTRATIVO_SEED_HEADERS_V1]
    assert once["dados_empresa_config"]["dados_morada"]["rotulo"] == "Dados de morada"

    twice = apply_administrativo_seed_v1(once)
    assert twice == once


def test_seed_keeps_edited_label_and_config():
    edited = {
        "additional_fields": [{"key": "custom_entidade", "label": "Igreja", "field_type": "header"}],
        "dados_empresa_config": {"dados_morada": {"rotulo": "Morada", "visivel": False, "ordem": 9}},
    }
    result = apply_administrativo_seed_v1(edited)
    entidade = [f for f in result["additional_fields"] if f["key"] == "custom_entidade"]
    assert entidade == [{"key": "custom_entidade", "label": "Igreja", "field_type": "header"}]
    assert result["dados_empresa_config"]["dados_morada"]["rotulo"] == "Morada"


def test_admin_tabs_come_from_configured_headers_with_configured_labels():
    setting = {"key": "administrativo", "process_additional_fields": [
        {"key": "custom_dados_empresa", "label": "Dados da Igreja", "field_type": "header"},
        {"key": "custom_utilizador", "label": "", "field_type": "header"},
    ]}
    tabs = resolve_process_tabs_v1("administrativo", [setting])
    assert [(tab.key, tab.label) for tab in tabs] == [("dados_empresa", "Dados da Igreja")]


def test_admin_tabs_without_config_have_no_code_labels():
    assert resolve_process_tabs_v1("administrativo", []) == []


def seeded_admin_setting():
    # Configuracao do menu administrativo como o builder entrega (seed aplicado).
    from appgenesis.services.administrativo_seed_v1 import ADMINISTRATIVO_SEED_HEADERS_V1

    return {
        "key": "administrativo",
        "label": "Administrativo",
        "process_additional_fields": [
            {"key": key, "label": label, "field_type": "header"} for key, label in ADMINISTRATIVO_SEED_HEADERS_V1
        ],
    }


def test_sessoes_seed_headers_and_section_idempotent():
    from appgenesis.services.administrativo_seed_v1 import apply_sessoes_seed_v1

    once = apply_sessoes_seed_v1({})
    assert [f["key"] for f in once["additional_fields"]] == [
        "custom_sessao", "custom_menu", "custom_departamentos", "custom_mensagens"
    ]
    assert once["sidebar_section"] == "sistema" and once["requires_admin"] is True
    assert apply_sessoes_seed_v1(once) == once


def test_sessoes_tabs_come_only_from_config():
    from appgenesis.services.process_tabs import resolve_process_tabs_v1

    assert resolve_process_tabs_v1("sessoes", []) == []


def test_abas_sessoes_acrescentam_as_faltantes_preservando_existentes():
    from appgenesis.services.administrativo_seed_v1 import seed_tabs_if_empty_v1

    seeded = seed_tabs_if_empty_v1("sessoes", {})
    assert [f["key"] for f in seeded["additional_fields"]] == [
        "custom_sessao", "custom_menu", "custom_departamentos", "custom_mensagens"
    ]
    so_uma = {"additional_fields": [{"key": "custom_menu", "label": "X", "field_type": "header"}]}
    atualizado = seed_tabs_if_empty_v1("sessoes", so_uma)
    assert atualizado is not so_uma
    assert atualizado["additional_fields"][0]["label"] == "X"
    assert [f["key"] for f in atualizado["additional_fields"]] == [
        "custom_menu", "custom_sessao", "custom_departamentos", "custom_mensagens"
    ]
    assert seed_tabs_if_empty_v1("calendario", {}) == {}

def test_adam_tab_is_seeded_and_respects_the_configured_label():
    config = apply_administrativo_seed_v1({
        "additional_fields": [{"key":"custom_adam", "label":"Serviços do Adam", "field_type":"header"}],
    })
    tabs = resolve_process_tabs_v1("administrativo", [
        {"key":"administrativo", "process_additional_fields":config["additional_fields"]},
    ])
    adam = next(tab for tab in tabs if tab.key == "adam")
    assert adam.target == "#adam-settings-card"
    assert adam.label == "Serviços do Adam"
    assert sum(tab.key == "adam" for tab in tabs) == 1


def test_seed_agenda_cria_lista_de_departamentos_e_regra_condicional_sem_duplicar():
    from appgenesis.services.administrativo_seed_v1 import apply_agenda_department_target_seed_v1

    original = {
        "additional_fields": [
            {"key": "custom_tipo_de_agendamento", "label": "Tipo", "field_type": "list"}
        ],
        "process_visible_fields": ["custom_tipo_de_agendamento"],
        "process_visible_field_rows": [{"field_key": "custom_tipo_de_agendamento", "header_key": ""}],
    }
    seeded = apply_agenda_department_target_seed_v1(original)
    target = next(item for item in seeded["additional_fields"] if item["key"] == "custom_departamento_alvo")

    assert target["field_type"] == "list"
    assert target["list_source_type"] == "active_departments"
    assert "custom_departamento_alvo" in seeded["process_visible_fields"]
    assert seeded["process_subsequent_fields"][0]["trigger_value"] == "Reunião"
    assert apply_agenda_department_target_seed_v1(seeded) == seeded

    from appgenesis.services.profile import get_hidden_process_targets_from_rules

    rule = seeded["process_subsequent_fields"]
    assert get_hidden_process_targets_from_rules(
        rule, {"custom_tipo_de_agendamento": "EVENTO"}
    ) == {"custom_departamento_alvo"}
    assert get_hidden_process_targets_from_rules(
        rule, {"custom_tipo_de_agendamento": "REUNIÃO"}
    ) == set()
