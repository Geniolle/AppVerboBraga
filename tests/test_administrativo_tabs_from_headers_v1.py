from __future__ import annotations

from appgenesis.services.process_tabs import administrativo_tab_target_v1, resolve_process_tabs_v1
from test_administrativo_seed_v1 import seeded_admin_setting


def _admin_setting(headers):
    return {
        "key": "administrativo",
        "label": "Administrativo",
        "process_additional_fields": [
            {"key": key, "label": label, "field_type": "header"} for key, label in headers
        ],
    }


def test_administrativo_seeded_tabs_match_seed_labels():
    tabs = resolve_process_tabs_v1("administrativo", [seeded_admin_setting()])
    assert [(t.key, t.label, t.target) for t in tabs] == [
        ("entidade", "Entidade", "#create-entity-card"),
        ("dados_empresa", "Dados da empresa", "#empresa-card"),
        ("utilizador", "Utilizador", "#create-user-card"),
        ("admin_sistema", "Administradores do sistema", "#system-admins-card"),
        ("funcoes_administrativas", "Funções administrativas", "#funcoes-administrativas-card"),
        ("perfil_de_autorizacao", "Perfil de autorização", "#auth-profile-card"),
        ("adam", "Adam", "#adam-settings-card"),
    ]


def test_administrativo_tabs_follow_configured_headers_order_and_label():
    tabs = resolve_process_tabs_v1(
        "administrativo",
        [_admin_setting([("custom_dados_empresa", "Empresa"), ("custom_entidade", "Entidade"), ("chave_desconhecida", "X")])],
    )
    assert [(t.key, t.label, t.target) for t in tabs] == [
        ("dados_empresa", "Empresa", "#empresa-card"),
        ("entidade", "Entidade", "#create-entity-card"),
    ]


def test_administrativo_header_without_label_is_not_shown():
    tabs = resolve_process_tabs_v1("administrativo", [_admin_setting([("custom_utilizador", "")])])
    assert tabs == []


def test_administrativo_tab_target_lookup():
    assert administrativo_tab_target_v1("dados_empresa") == "#empresa-card"
    assert administrativo_tab_target_v1("adam") == "#adam-settings-card"
    assert administrativo_tab_target_v1("nao_existe") == ""


def test_cabecalho_funcoes_administrativas_abre_as_funcoes_e_nao_o_perfil():
    from appgenesis.admin_subprocesses.registry import FUNCTIONS_ADMIN_CONFIG
    from appgenesis.services.administrativo_seed_v1 import ADMINISTRATIVO_SEED_HEADERS_V1
    from appgenesis.services.process_tabs import ADMINISTRATIVO_HEADER_TABS_V1

    labels = dict(ADMINISTRATIVO_SEED_HEADERS_V1)
    tab, target = ADMINISTRATIVO_HEADER_TABS_V1["custom_funcoes_administrativas"]
    assert labels["custom_funcoes_administrativas"] == "Funções administrativas"
    assert tab == FUNCTIONS_ADMIN_CONFIG.key
    assert target == "#" + FUNCTIONS_ADMIN_CONFIG.default_target
    assert ADMINISTRATIVO_HEADER_TABS_V1["custom_perfil_de_autorizacao"][0] == "perfil_de_autorizacao"
