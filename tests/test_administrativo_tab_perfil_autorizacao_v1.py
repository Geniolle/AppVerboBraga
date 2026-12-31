from appgenesis.admin_subprocesses.registry import get_admin_subprocess_config
from appgenesis.services.process_tabs import resolve_process_tabs_v1
from test_administrativo_seed_v1 import seeded_admin_setting


def test_administrativo_has_perfil_de_autorizacao_tab_after_fixed_tabs():
    tabs = resolve_process_tabs_v1("administrativo", [seeded_admin_setting()])
    # Regra global: abas do Administrativo por ordem A a Z do nome.
    assert [tab.key for tab in tabs] == ["adam", "admin_sistema", "dados_empresa", "entidade", "funcoes_administrativas", "perfil_de_autorizacao", "utilizador"]
    assert tabs[4].label == "Funções administrativas"
    assert tabs[4].target == "#funcoes-administrativas-card"
    assert tabs[5].label == "Perfil de autorização"
    assert tabs[5].target == "#auth-profile-card"


def test_auth_profile_card_is_visible_in_administrativo_scope():
    scope = get_admin_subprocess_config("perfil_de_autorizacao").menu_scope
    assert "administrativo" in scope.split(",")
    assert "perfil_de_autorizacao" in scope.split(",")
