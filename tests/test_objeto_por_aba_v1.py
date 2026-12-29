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
