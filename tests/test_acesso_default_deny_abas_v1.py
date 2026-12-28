"""Default deny de abas e cabecalhos: so o que o perfil aplicavel com exibir der fica visivel."""
from types import SimpleNamespace

from appgenesis.services import access_filter as af


def test_sem_perfil_aplicavel_oculta_todas_as_abas_do_menu():
    assert af.hidden_by_default_deny_v1({"sala", "consulta_1"}, set()) == {"sala", "consulta_1"}


def test_aba_permitida_pelo_perfil_fica_visivel_e_as_outras_ocultas():
    assert af.hidden_by_default_deny_v1({"sala", "consulta_1"}, {"sala"}) == {"consulta_1"}


def test_perfil_todos_os_cabecalhos_nao_oculta_nada():
    assert af.hidden_by_default_deny_v1({"sala", "consulta_1"}, {af.TAB_WILDCARD_V1}) == set()


def test_consulta_fora_do_perfil_fica_oculta_mesmo_com_cabecalho_permitido():
    # Caso Reporte Infantil (Colaborador): so a aba "custom_reporte_sala" no perfil.
    assert af.hidden_by_default_deny_v1({"custom_reporte_sala", "consulta_f6cb089f"}, {"custom_reporte_sala"}) == {
        "consulta_f6cb089f"
    }


class _Session:
    def execute(self, *_a, **_k):
        return SimpleNamespace(scalar=lambda: None)


def test_abas_do_menu_vem_de_cabecalhos_consultas_e_cabecalhos_de_configuracao(monkeypatch):
    rows = [{
        "key": "app_reporte",
        "process_visible_field_rows": [{"field_key": "d", "header_key": "custom_reporte_sala"}],
        "menu_config": {
            "additional_fields": [{"key": "custom_reporte_sala", "field_type": "header"}, {"key": "x", "field_type": "text"}],
            "query_tabs": [{"key": "consulta_f6cb089f"}],
        },
    }, {"key": "outro", "process_visible_field_rows": [{"header_key": "nao_entra"}]}]
    monkeypatch.setattr("appgenesis.menu_settings.get_sidebar_menu_settings", lambda *a, **k: rows)
    assert af._menu_tab_keys_v1(_Session(), 1, "app_reporte") == {"custom_reporte_sala", "consulta_f6cb089f"}


def test_menus_core_ficam_visiveis_sem_funcao(monkeypatch):
    monkeypatch.setattr(af, "_function_menu_keys_v1", lambda *a, **k: set())
    allowed = af.resolve_allowed_menu_keys_v1(_Session(), entity_id=1, user_system_type="default", user_id=9)
    assert allowed == set(af.CORE_MENU_KEYS_V1)
    assert {"home", "meu_perfil", "agenda", "ausencias", "minhas_escalas"} <= allowed


def test_campos_sem_funcao_ficam_ocultos_e_core_nao_e_restringido(monkeypatch):
    monkeypatch.setattr(af, "user_system_type_v1", lambda *a, **k: "default")
    monkeypatch.setattr(af, "_user_functions_v1", lambda *a, **k: (False, False, set()))
    assert af.object_field_modes_v1(_Session(), entity_id=1, user_id=9, menu_key="musicas") == {}
    assert af.object_field_modes_v1(_Session(), entity_id=1, user_id=9, menu_key="meu_perfil") is None
