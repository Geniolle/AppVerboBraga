from __future__ import annotations

from appgenesis.services.process_tabs import resolve_process_tabs_v1


def _sessoes_setting(headers):
    return {
        "key": "sessoes",
        "label": "Definições",
        "process_additional_fields": [
            {"key": key, "label": label, "field_type": "header"} for key, label in headers
        ],
    }


def test_sessoes_tabs_follow_header_names_and_order():
    tabs = resolve_process_tabs_v1(
        "sessoes",
        [_sessoes_setting([
            ("custom_sessao", "Sessões"),
            ("custom_menu", "Menu"),
            ("custom_departamentos", "Departamentos"),
            ("custom_mensagens", "Envios de mensagem"),
        ])],
    )
    assert [(t.key, t.label, t.target) for t in tabs] == [
        ("sessoes", "Sessões", "#admin-sidebar-sections-card"),
        ("contas", "Menu", "#menu-subprocess-card-active"),
        ("departamentos", "Departamentos", "#departamentos-card"),
        ("mensagens", "Envios de mensagem", "#mensagens-settings-card"),
    ]


def test_sessoes_tabs_renamed_header_changes_tab_label():
    tabs = resolve_process_tabs_v1("sessoes", [_sessoes_setting([("custom_sessao", "Sessão")])])
    assert [(t.key, t.label) for t in tabs] == [("sessoes", "Sessão")]


def test_sessoes_tabs_empty_when_no_setting():
    # Sem fallback no codigo: abas so da configuracao (migracao dadosempresa01 cria as linhas).
    tabs = resolve_process_tabs_v1("sessoes", [])
    assert tabs == []
