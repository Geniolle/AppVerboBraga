"""Permissão própria do Adam no perfil: sem menu novo e sem acesso ao Administrativo."""
from types import SimpleNamespace

import pytest

from appgenesis.admin_subprocesses.repositories.auth_profile_repository import AuthorizationProfileAdminRepository
from appgenesis.domains.adam import context
from appgenesis.services import access_filter, transport_requests
from appgenesis.services.profile import resolve_active_menu_options_v1, resolve_active_tab_options_v1


class _Session:
    def execute(self, *_a, **_k):
        return SimpleNamespace(scalar=lambda: None)


def _setting(key, section, label=None):
    return {"key": key, "label": label or key, "is_active": True, "is_deleted": False, "sidebar_section_key": section}


def _profile(menu, tab, status="ativo", level="v2:exibir"):
    return {"key": "adam_lider", "status": status, "menu_origin": menu, "tab_origin": tab, "authorization_level": level}


@pytest.fixture
def access(monkeypatch):
    """Pessoa sem administração, com um só perfil vindo de uma função."""
    def configure(*profiles):
        monkeypatch.setattr(access_filter, "user_system_type_v1", lambda *a, **k: "default")
        monkeypatch.setattr(access_filter, "_support_read_only_entity_v1", lambda *a, **k: False)
        monkeypatch.setattr(access_filter, "_user_functions_v1", lambda *a, **k: (False, False, {"adam_lider"}))
        monkeypatch.setattr(AuthorizationProfileAdminRepository, "list_rows", lambda self, *a, **k: list(profiles))
        return _Session()
    return configure


def _ctx(**changes):
    values = dict(user_id=193, entity_id=1, email="x", visible={"home", "membresia"}, admin=False,
                  read_only=False, settings={"enabled": True})
    return context.Context(**{**values, **changes})


def test_perfil_adam_da_o_adam_sem_administrativo(access):
    session = access(_profile("adam", "adam:todos"))
    assert context.can_use(session, _ctx())
    assert not context.can_administer(session, _ctx())
    actions = access_filter.resolve_menu_actions_map_v1(
        session, entity_id=1, user_system_type="default", menu_keys=["administrativo", "sessoes", "adam"], user_id=193)
    assert actions == {"administrativo": frozenset(), "sessoes": frozenset(), "adam": frozenset({"exibir"})}


@pytest.mark.parametrize("profile", [
    _profile("agenda", "agenda:todos"),
    _profile("adam", "adam:todos", status="inativo"),
    _profile("adam", "adam:todos", level="v2:editar"),
    _profile("todos@sistema", "todos@sistema:todos"),
])
def test_sem_permissao_propria_nao_ha_adam(access, monkeypatch, profile):
    monkeypatch.setattr(access_filter, "_menu_section_by_key_v1", lambda *a: {"administrativo": "sistema"})
    assert not context.can_use(access(profile), _ctx())


@pytest.mark.parametrize("changes", [{"settings": {}}, {"read_only": True}])
def test_adam_desligado_ou_so_leitura_continua_fechado(access, changes):
    assert not context.can_use(access(_profile("adam", "adam:todos")), _ctx(**changes))


def test_opcao_adam_no_formulario_na_sessao_do_administrativo():
    settings = [_setting("administrativo", "sistema"), _setting("home", "geral")]
    adam = [option for option in resolve_active_menu_options_v1(settings) if option["value"] == "adam"]
    assert adam == [{"value": "adam", "label": "Adam", "section": "sistema"}]
    tabs = [option["value"] for option in resolve_active_tab_options_v1(settings) if option["menu"] == "adam"]
    assert tabs == ["adam:todos"]


def test_opcao_adam_nao_duplica_um_menu_com_a_mesma_chave():
    settings = [_setting("administrativo", "sistema"), _setting("adam", "geral")]
    assert [o["value"] for o in resolve_active_menu_options_v1(settings)].count("adam") == 1


@pytest.mark.parametrize("menu, level, expected", [
    ("administrativo", "v2:exibir", False),
    ("administrativo", "v2:exibir,editar", False),
    ("sessoes", "v2:exibir", False),
    ("sessoes", "v2:exibir,editar", True),
])
def test_transportes_exigem_editar_definicoes(access, menu, level, expected):
    session = access(_profile(menu, f"{menu}:todos", level=level))
    assert transport_requests.can_use_transports_v1(session, {"id": 193, "login_email": "x"}, 1) is expected


def test_browser_so_recebe_as_abas_do_perfil():
    from appgenesis.services.process_tabs import restrict_admin_process_tabs_v1

    tabs = [{"key": "utilizador", "label": "Utilizador"}, {"key": "transportes", "label": "Transportes"}]
    settings = [{"key": "administrativo", "process_tabs": tabs}, {"key": "sessoes", "process_tabs": [{"key": "contas"}]}]
    restrict_admin_process_tabs_v1(settings, None)
    assert settings[0]["process_tabs"] == tabs
    restrict_admin_process_tabs_v1(settings, frozenset({"utilizador"}))
    assert [tab["key"] for tab in settings[0]["process_tabs"]] == ["utilizador"]
    assert settings[1]["process_tabs"] == [{"key": "contas"}]


def test_configuracao_envia_a_chave_de_cada_aba():
    """Sem a chave, a restricao por perfil esconderia todas as abas."""
    import inspect
    from appgenesis import menu_settings

    assert '{"key": tab.key, "label": tab.label, "target": tab.target}' in inspect.getsource(menu_settings)
