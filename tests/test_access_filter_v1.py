from types import SimpleNamespace

import pytest

from appgenesis.services import access_filter as af


class _FakeSession:
    def execute(self, *_args, **_kwargs):
        # Sem vinculos de departamento: a leitura de pares devolve vazio.
        return SimpleNamespace(scalar=lambda: 1001, all=lambda: [])

    def scalar(self, *_args, **_kwargs):
        # Sem vinculo de Owner: nao ha ligacao de suporte para o utilizador.
        return None


FUNCTIONS = [
    {"key": "user", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "default", "authorization_profiles": ["perfil_user"], "user_ids": [7]},
    {"key": "admin", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "owner", "authorization_profiles": ["__all__"], "user_ids": []},
    {"key": "inativa", "department_id": "9", "role_id": "9", "status": "inativo", "system_profile": "default", "authorization_profiles": ["perfil_extra"], "user_ids": [7]},
]
PROFILES = [
    {"key": "perfil_user", "status": "ativo", "menu_origin": "meu_perfil"},
    {"key": "perfil_extra", "status": "ativo", "menu_origin": "agenda"},
    {"key": "perfil_morto", "status": "inativo", "menu_origin": "membresia"},
]


@pytest.fixture(autouse=True)
def _sem_menus_core(monkeypatch):
    # Estes testes medem so o que as funcoes dao; os menus core tem testes proprios (test_acesso_default_deny_abas_v1).
    monkeypatch.setattr(af, "CORE_MENU_KEYS_V1", frozenset())


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setattr(af.FunctionsAdminRepository, "list_rows", lambda self, session, context=None: FUNCTIONS)
    monkeypatch.setattr(af.AuthorizationProfileAdminRepository, "list_rows", lambda self, session, context=None: PROFILES)


def test_organization_metadata_does_not_assign_menus(enabled, monkeypatch):
    for row in FUNCTIONS:
        monkeypatch.setitem(row, "values", {"department_id": "1", "role_id": "2"})
    for user_id, menus in ((7, {"meu_perfil"}), (99, set())):
        assert af.resolve_allowed_menu_keys_v1(
            _FakeSession(), entity_id=1, user_system_type="default", user_id=user_id
        ) == menus


def test_old_env_var_does_not_disable_filter(enabled, monkeypatch):
    # Filtro sempre ligado: a antiga APPGENESIS_ACCESS_FILTER_V1=0 ja nao o desliga.
    monkeypatch.setenv("APPGENESIS_ACCESS_FILTER_V1", "0")
    assert af.access_filter_enabled() is True
    assert af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=1, user_system_type="default", user_id=99) == set()


def test_owner_without_function_gets_no_menus_and_no_actions(enabled):
    # Sem excecao: o Owner tambem so tem o que as funcoes atribuidas lhe dao.
    assert af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=1, user_system_type="owner", user_id=99) == set()
    actions = af.resolve_menu_actions_v1(_FakeSession(), entity_id=1, user_system_type="owner", menu_key="agenda", user_id=99)
    assert actions == frozenset()


def test_no_entity_means_nothing(enabled):
    assert af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=None, user_system_type="owner", user_id=5) == set()


def test_user_gets_menus_of_function_profiles_only(enabled):
    allowed = af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=1, user_system_type="default", user_id=7)
    assert allowed == {"meu_perfil"}


def test_inactive_function_and_profile_are_ignored(enabled):
    allowed = af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=1, user_system_type="default", user_id=7)
    assert "agenda" not in allowed and "membresia" not in allowed


def test_user_without_assigned_functions_gets_no_menus(enabled):
    # So valem as funcoes atribuidas na ficha do utilizador (mais as automaticas).
    allowed = af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=1, user_system_type="default", user_id=99)
    assert allowed == set()


def test_all_profiles_marker_gives_every_active_profile_menu(monkeypatch):
    monkeypatch.setattr(af.FunctionsAdminRepository, "list_rows", lambda self, session, context=None: [
        {"key": "x", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "super_user", "authorization_profiles": ["__all__"], "user_ids": [7]},
    ])
    monkeypatch.setattr(af.AuthorizationProfileAdminRepository, "list_rows", lambda self, session, context=None: PROFILES)
    allowed = af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=1, user_system_type="super_user", user_id=7)
    assert allowed == {"meu_perfil", "agenda"}


def test_apply_filter_keeps_only_allowed():
    assert af.apply_access_filter_to_menu_keys_v1({"home", "agenda", "x"}, {"agenda"}) == {"agenda"}
    assert af.apply_access_filter_to_menu_keys_v1({"home", "x"}, None) == {"home", "x"}
    assert af.apply_access_filter_to_menu_keys_v1({"home"}, set()) == set()


LEVEL_PROFILES = [
    {"key": "perfil_ver", "status": "ativo", "menu_origin": "meu_perfil", "authorization_level": "exibir"},
    {"key": "perfil_edit", "status": "ativo", "menu_origin": "agenda", "authorization_level": "exibir,editar,criar"},
    {"key": "perfil_legado", "status": "ativo", "menu_origin": "agenda", "authorization_level": "editar"},
]


@pytest.fixture
def levels(monkeypatch):
    monkeypatch.setattr(af.FunctionsAdminRepository, "list_rows", lambda self, session, context=None: [
        {"key": "user", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "default", "authorization_profiles": ["perfil_ver", "perfil_edit", "perfil_legado"], "user_ids": [7]},
    ])
    monkeypatch.setattr(af.AuthorizationProfileAdminRepository, "list_rows", lambda self, session, context=None: LEVEL_PROFILES)


def test_exibir_profile_gives_only_exibir(levels):
    actions = af.resolve_menu_actions_v1(_FakeSession(), entity_id=1, user_system_type="default", menu_key="meu_perfil", user_id=7)
    assert actions == {"exibir"}


def test_multiple_profiles_union_actions_and_legacy_editar_is_full(levels):
    actions = af.resolve_menu_actions_v1(_FakeSession(), entity_id=1, user_system_type="default", menu_key="agenda", user_id=7)
    assert actions == {"exibir", "editar", "criar", "eliminar"}


def test_menu_without_profile_has_no_actions(levels):
    actions = af.resolve_menu_actions_v1(_FakeSession(), entity_id=1, user_system_type="default", menu_key="membresia", user_id=7)
    assert actions == frozenset()


# "Todos os menus" de uma sessao: o perfil vale para todos os menus dessa sessao.
ALL_MENUS_PROFILES = [
    {"key": "igreja_toda", "status": "ativo", "menu_origin": "todos@igreja", "authorization_level": "v2:exibir,criar"},
]
SECTION_BY_MENU = {"membresia": "igreja", "musicas": "igreja", "home": "geral", "entradas": "tesouraria"}


@pytest.fixture
def all_menus(monkeypatch):
    monkeypatch.setattr(af.FunctionsAdminRepository, "list_rows", lambda self, session, context=None: [
        {"key": "user", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "default", "authorization_profiles": ["igreja_toda"], "user_ids": [7]},
    ])
    monkeypatch.setattr(af.AuthorizationProfileAdminRepository, "list_rows", lambda self, session, context=None: ALL_MENUS_PROFILES)
    monkeypatch.setattr(af, "_menu_section_by_key_v1", lambda session, entity_id: SECTION_BY_MENU)


def test_all_menus_profile_allows_every_menu_of_its_section_only(all_menus):
    allowed = af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=1, user_system_type="default", user_id=7)
    assert allowed == {"membresia", "musicas"}


def test_all_menus_profile_gives_its_actions_only_inside_its_section(all_menus):
    assert af.resolve_menu_actions_v1(_FakeSession(), entity_id=1, user_system_type="default", menu_key="musicas", user_id=7) == {"exibir", "criar"}
    assert af.resolve_menu_actions_v1(_FakeSession(), entity_id=1, user_system_type="default", menu_key="entradas", user_id=7) == frozenset()


# So contam as funcoes atribuidas ao utilizador (o Perfil no sistema ja nao atribui funcoes).
def test_only_assigned_functions_apply():
    functions = [
        {"key": "user", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "default", "authorization_profiles": ["a"], "user_ids": []},
        {"key": "extra", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "legado", "authorization_profiles": ["b"], "user_ids": [5]},
        {"key": "off", "department_id": "9", "role_id": "9", "status": "inativo", "system_profile": "default", "authorization_profiles": ["c"], "user_ids": [5]},
    ]
    assert [f["key"] for f in af.functions_for_user_v1(functions, user_id=5, user_system_type="default")] == ["extra"]
    # Sem atribuicoes nao ha funcoes, mesmo com o Perfil no sistema igual.
    assert af.functions_for_user_v1(functions, user_id=9, user_system_type="default") == []
    assert af.functions_for_user_v1(functions, user_id=None, user_system_type="default") == []


def test_allowed_menus_use_assigned_function_of_the_user(monkeypatch):
    monkeypatch.setattr(af.FunctionsAdminRepository, "list_rows", lambda self, session, context=None: [
        {"key": "user", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "default", "authorization_profiles": ["perfil_user"], "user_ids": [6]},
        {"key": "extra", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "legado", "authorization_profiles": ["perfil_extra"], "user_ids": [5]},
    ])
    monkeypatch.setattr(af.AuthorizationProfileAdminRepository, "list_rows", lambda self, session, context=None: PROFILES)
    assert af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=1, user_system_type="default", user_id=5) == {"agenda"}
    assert af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=1, user_system_type="default", user_id=6) == {"meu_perfil"}


def test_base_function_applies_even_when_user_has_other_assignments():
    functions = [
        {"key": "dados_basicos", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "default", "base": True, "authorization_profiles": ["m"], "user_ids": []},
        {"key": "extra", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "legado", "authorization_profiles": ["e"], "user_ids": [5]},
        {"key": "legado", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "legado", "authorization_profiles": ["l"], "user_ids": []},
    ]
    # Utilizador 5 tem "extra" atribuida: vale ela + a base.
    assert [f["key"] for f in af.functions_for_user_v1(functions, user_id=5, user_system_type="legado")] == ["dados_basicos", "extra"]
    # Sem atribuicoes: so a funcao automatica.
    assert [f["key"] for f in af.functions_for_user_v1(functions, user_id=9, user_system_type="legado")] == ["dados_basicos"]


ALL_MENUS_FUNCTIONS = [
    {"key": "administrador_owner", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "owner", "authorization_profiles": ["__all__"], "all_menus": True, "user_ids": [5]},
    {"key": "user", "department_id": "9", "role_id": "9", "status": "ativo", "system_profile": "default", "authorization_profiles": ["perfil_user"], "user_ids": [7]},
]
ENTITY_MENUS = {"meu_perfil": "geral", "administrativo": "definicoes", "musica": "ministerios", "sem_sessao": ""}


@pytest.fixture
def all_menus_enabled(monkeypatch):
    monkeypatch.setattr(af.FunctionsAdminRepository, "list_rows", lambda self, session, context=None: ALL_MENUS_FUNCTIONS)
    monkeypatch.setattr(af.AuthorizationProfileAdminRepository, "list_rows", lambda self, session, context=None: PROFILES)
    monkeypatch.setattr(af, "_menu_section_by_key_v1", lambda session, entity_id: dict(ENTITY_MENUS))


def test_all_menus_function_gives_every_entity_menu(all_menus_enabled):
    # Funcao "Administrador (Owner)": todos os menus da entidade, mesmo sem perfil nem sessao.
    allowed = af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=1, user_system_type="legado", user_id=5)
    assert allowed == set(ENTITY_MENUS)


def test_all_menus_function_gives_every_action(all_menus_enabled):
    actions = af.resolve_menu_actions_v1(
        _FakeSession(), entity_id=1, user_system_type="legado", menu_key="musica", user_id=5
    )
    assert actions == frozenset(af.ALL_ACTIONS)


def test_all_menus_function_only_for_assigned_users(all_menus_enabled):
    allowed = af.resolve_allowed_menu_keys_v1(_FakeSession(), entity_id=1, user_system_type="default", user_id=7)
    assert allowed == {"meu_perfil"}


def test_actions_map_gives_each_menu_its_own_actions(levels):
    # A pagina recebe as acoes de todos os menus visiveis (navegacao sem recarregar).
    actions = af.resolve_menu_actions_map_v1(
        _FakeSession(), entity_id=1, user_system_type="default", menu_keys=["meu_perfil", "agenda", "membresia"], user_id=7
    )
    assert actions == {
        "meu_perfil": {"exibir"},
        "agenda": {"exibir", "editar", "criar", "eliminar"},
        "membresia": frozenset(),
    }
