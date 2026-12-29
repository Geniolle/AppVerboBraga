"""Objeto de autorizacao por aba (docs/specs/objeto-por-aba-v1.md), fase 1: leitura dos tokens."""

from appgenesis.services.access_filter import objeto_field_modes_from_text_v1


def _modes(objeto: str, tab: str | None, *, can_edit: bool = True, menu_origin: str = "app_reporte"):
    return sorted(
        objeto_field_modes_from_text_v1(
            objeto, clean_menu_key="app_reporte", menu_origin=menu_origin, can_edit=can_edit, tab=tab,
        )
    )


def test_token_sem_aba_vale_em_todas_as_abas():
    assert _modes("app_reporte.custom_data", "custom_reporte_sala") == [("custom_data", "edit")]
    assert _modes("app_reporte.custom_data", "custom_reporte_ocorrencia") == [("custom_data", "edit")]


def test_token_com_aba_so_vale_nessa_aba():
    token = "app_reporte.custom_status@custom_reporte_ocorrencia"
    assert _modes(token, "custom_reporte_ocorrencia") == [("custom_status", "edit")]
    assert _modes(token, "custom_reporte_sala") == []


def test_sem_aba_pedida_token_com_aba_nao_vale():
    # Leitura sem aba (ex.: save sem aba conhecida) = fail closed.
    assert _modes("app_reporte.custom_status@custom_reporte_ocorrencia", None) == []


def test_todos_vale_em_qualquer_aba_e_sem_aba_pedida():
    assert _modes("app_reporte.custom_status@todos", "custom_reporte_sala") == [("custom_status", "edit")]
    assert _modes("app_reporte.custom_status@todos", None) == [("custom_status", "edit")]


def test_visualizar_com_aba_mantem_so_visualizar():
    token = "app_reporte.custom_resolucao_do_incidente@custom_reporte_ocorrencia:v"
    assert _modes(token, "custom_reporte_ocorrencia") == [("custom_resolucao_do_incidente", "view")]


def test_sem_editar_no_perfil_fica_so_visualizar():
    assert _modes("app_reporte.custom_status@custom_reporte_ocorrencia", "custom_reporte_ocorrencia", can_edit=False) == [
        ("custom_status", "view")
    ]


def test_outro_processo_e_ignorado():
    assert _modes("outro.custom_status@custom_reporte_ocorrencia", "custom_reporte_ocorrencia") == []


def test_token_antigo_sem_processo_usa_o_menu_de_origem():
    assert _modes("custom_data", "custom_reporte_sala") == [("custom_data", "edit")]


def _settings():
    return [
        {
            "key": "app_reporte",
            "menu_config": {
                "query_tabs": [
                    {"key": "custom_reporte_ocorrencia", "label": "Reporte ocorrência", "source_section": "custom_reporte_sala"}
                ]
            },
            "process_field_options": [
                {"key": "custom_data", "label": "Data", "field_type": "date"},
                {"key": "custom_status", "label": "Status incidente", "field_type": "select"},
                {"key": "custom_resolucao_do_incidente", "label": "Resolução do incidente", "field_type": "textarea"},
                {"key": "custom_cabecalho_outro", "label": "Outro", "field_type": "text"},
            ],
            "process_visible_field_rows": [
                {"field_key": "custom_data", "header_key": "custom_reporte_sala"},
                {"field_key": "custom_status", "header_key": "custom_reporte_sala"},
                {"field_key": "custom_resolucao_do_incidente", "header_key": "custom_reporte_sala"},
                {"field_key": "custom_cabecalho_outro", "header_key": "custom_outro"},
            ],
        }
    ]


def test_consulta_oferece_campos_da_seccao_de_origem_marcados_na_consulta():
    from appgenesis.services.profile import resolve_auth_object_options_v1

    options, groups = resolve_auth_object_options_v1(_settings(), ["app_reporte:custom_reporte_ocorrencia"])
    values = [value for value, _label in options]
    assert "app_reporte.custom_status@custom_reporte_ocorrencia" in values
    assert "app_reporte.custom_resolucao_do_incidente@custom_reporte_ocorrencia" in values
    assert "app_reporte.custom_cabecalho_outro@custom_reporte_ocorrencia" not in values
    assert ("app_reporte.custom_status@custom_reporte_ocorrencia", "app_reporte:custom_reporte_ocorrencia") in groups


def test_cabecalho_normal_continua_sem_sufixo():
    from appgenesis.services.profile import resolve_auth_object_options_v1

    options, _ = resolve_auth_object_options_v1(_settings(), ["app_reporte:custom_reporte_sala"])
    values = [value for value, _label in options]
    assert "app_reporte.custom_status" in values
    assert "app_reporte.custom_cabecalho_outro" not in values


def test_tab_coringa_devolve_todas_as_abas_para_o_menu():
    token = "app_reporte.custom_status@custom_reporte_ocorrencia,app_reporte.custom_data"
    assert sorted(_modes(token, "*")) == [("custom_data", "edit"), ("custom_status", "edit")]


def test_tokens_com_aba_ficam_com_o_escopo_para_o_browser():
    from appgenesis.services.access_filter import objeto_tokens_v1

    assert objeto_tokens_v1(
        "app_reporte.custom_status@custom_reporte_ocorrencia:v,app_reporte.custom_data,app_reporte.custom_x@todos",
        clean_menu_key="app_reporte", menu_origin="app_reporte", can_edit=True,
    ) == [
        ("custom_status", "view", "custom_reporte_ocorrencia"),
        ("custom_data", "edit", "*"),
        ("custom_x", "edit", "*"),
    ]
