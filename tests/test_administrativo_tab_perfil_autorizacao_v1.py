from appgenesis.admin_subprocesses.registry import get_admin_subprocess_config
from appgenesis.services.process_tabs import resolve_process_tabs_v1
from test_administrativo_seed_v1 import seeded_admin_setting


def test_administrativo_has_perfil_de_autorizacao_tab_after_fixed_tabs():
    tabs = resolve_process_tabs_v1("administrativo", [seeded_admin_setting()])
    assert [tab.key for tab in tabs] == ["entidade", "dados_empresa", "utilizador", "admin_sistema", "perfil_de_autorizacao", "funcoes_administrativas", "adam"]
    assert tabs[4].label == "Funções administrativas"
    assert tabs[4].target == "#auth-profile-card"
    assert tabs[5].label == "Perfil de autorização"
    assert tabs[5].target == "#funcoes-administrativas-card"


def test_auth_profile_card_is_visible_in_administrativo_scope():
    scope = get_admin_subprocess_config("perfil_de_autorizacao").menu_scope
    assert "administrativo" in scope.split(",")
    assert "perfil_de_autorizacao" in scope.split(",")
