from __future__ import annotations

from appgenesis.services.process_tabs import administrativo_tab_target_v1, resolve_process_tabs_v1


def _admin_setting(headers):
    return {
        "key": "administrativo",
        "label": "Administrativo",
        "process_additional_fields": [
            {"key": key, "label": label, "field_type": "header"} for key, label in headers
        ],
    }


def test_administrativo_seed_tabs_without_configuration():
    tabs = resolve_process_tabs_v1("administrativo", [])
    assert [(t.key, t.label, t.target) for t in tabs] == [
        ("entidade", "Entidade", "#create-entity-card"),
        ("dados_empresa", "Dados da empresa", "#empresa-card"),
        ("utilizador", "Utilizador", "#create-user-card"),
        ("admin_sistema", "Administradores do sistema", "#system-admins-card"),
        ("perfil_de_autorizacao", "Funções administrativas", "#auth-profile-card"),
        ("funcoes_administrativas", "Perfil de autorização", "#funcoes-administrativas-card"),
    ]


def test_administrativo_tabs_follow_configured_headers_order_and_label():
    tabs = resolve_process_tabs_v1(
        "administrativo",
        [_admin_setting([("dados_empresa", "Empresa"), ("entidade", "Entidade"), ("chave_desconhecida", "X")])],
    )
    assert [(t.key, t.label, t.target) for t in tabs] == [
        ("dados_empresa", "Empresa", "#empresa-card"),
        ("entidade", "Entidade", "#create-entity-card"),
    ]


def test_administrativo_header_without_label_uses_seed_label():
    tabs = resolve_process_tabs_v1("administrativo", [_admin_setting([("utilizador", "")])])
    assert [(t.key, t.label) for t in tabs] == [("utilizador", "Utilizador")]


def test_administrativo_tab_target_lookup():
    assert administrativo_tab_target_v1("dados_empresa") == "#empresa-card"
    assert administrativo_tab_target_v1("nao_existe") == ""
