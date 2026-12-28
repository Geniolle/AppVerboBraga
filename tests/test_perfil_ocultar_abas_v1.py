"""Perfil de autorização: "Ocultar abas" de um processo."""

from types import SimpleNamespace

from appgenesis.services import access_filter as af
from appgenesis.services.profile import resolve_active_tab_options_v1, resolve_auth_hidden_tab_options_v1


class _Session:
    def execute(self, *_a, **_k):
        return SimpleNamespace(scalar_one_or_none=lambda: "", scalar=lambda: 1001)


def _profile(key, hidden):
    return {"key": key, "status": "ativo", "authorization_level": "exibir",
            "menu_origin": "app_reporte", "abas_ocultas": hidden}


def _hidden(monkeypatch, profiles):
    class _Repo:
        def __init__(self, *a, **k):
            pass

        def list_rows(self, *a, **k):
            return profiles

    monkeypatch.setattr(af, "AuthorizationProfileAdminRepository", _Repo)
    monkeypatch.setattr(af, "_user_functions_v1", lambda *a, **k: (False, False, {p["key"] for p in profiles}))
    monkeypatch.setattr(af, "_menu_tab_keys_v1", lambda *a, **k: {"consulta_1", "sala"})
    return af.hidden_tab_keys_v1(_Session(), entity_id=1, user_id=5, menu_key="app_reporte")


def test_aba_so_desaparece_se_todos_os_perfis_a_ocultarem(monkeypatch):
    colaborador = _profile("colab", "app_reporte.consulta_1,outro.consulta_2")
    assert _hidden(monkeypatch, [colaborador]) == {"consulta_1"}
    assert _hidden(monkeypatch, [colaborador, _profile("lider", "")]) == set()


def test_ocultar_guarda_a_lista_completa_para_as_telas_administrativas():
    setting = {
        "process_visible_field_rows": [{"field_key": "a", "header_key": "sala"}, {"field_key": "b", "header_key": "extra"}],
        "menu_config": {"query_tabs": [{"key": "consulta_1"}]},
    }
    af.hide_process_tabs_v1(setting, frozenset({"consulta_1", "extra"}))
    assert [row["field_key"] for row in setting["process_visible_field_rows"]] == ["a"]
    assert setting["menu_config"]["query_tabs"] == []
    assert setting["_objeto_full"]["menu_config"]["query_tabs"] == [{"key": "consulta_1"}]
    assert len(setting["_objeto_full"]["process_visible_field_rows"]) == 2


def test_opcoes_do_perfil_incluem_as_abas_de_consulta():
    setting = {
        "key": "app_reporte",
        "is_list_process": True,
        "process_visible_field_rows": [{"field_key": "d", "header_key": "sala"}],
        "menu_config": {"query_tabs": [{"key": "consulta_1", "label": "Ocorrências", "source_section": "sala"}]},
    }
    options, groups = resolve_auth_hidden_tab_options_v1([setting], ["app_reporte:sala"])
    assert [value for value, _ in options] == ["app_reporte.sala", "app_reporte.consulta_1", "app_reporte.__inativos"]
    assert ("app_reporte.consulta_1", "app_reporte:sala") in groups


def test_aba_de_consulta_nao_e_um_cabecalho_do_perfil():
    setting = {
        "key": "app_reporte",
        "label": "Reporte",
        "is_active": True,
        "is_list_process": True,
        "process_visible_field_rows": [{"field_key": "d", "header_key": "sala"}],
        "menu_config": {"query_tabs": [{"key": "consulta_1", "label": "Ocorrências", "source_section": "sala"}]},
    }
    values = [option["value"] for option in resolve_active_tab_options_v1([setting])]
    assert values == ["app_reporte:todos", "app_reporte:sala"]


def test_registos_inativos_marca_o_processo():
    setting = {"key": "app_reporte"}
    af.hide_process_tabs_v1(setting, frozenset({"__inativos"}))
    assert setting["hide_inactive_records"] is True
