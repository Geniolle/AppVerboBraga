"""Abas do Administrativo por perfil: perfil com Cabecalho concreto mostra so essa aba."""
from types import SimpleNamespace

from appgenesis.services import access_filter
from appgenesis.admin_subprocesses.repositories.auth_profile_repository import AuthorizationProfileAdminRepository


class _Session:
    def execute(self, *_a, **_k):
        return SimpleNamespace(scalar=lambda: None)


def _run(monkeypatch, profiles, profile_keys=("adam_lider",)):
    monkeypatch.setattr(access_filter, "user_system_type_v1", lambda *a, **k: "default")
    monkeypatch.setattr(access_filter, "_user_functions_v1", lambda *a, **k: (False, False, set(profile_keys)))
    monkeypatch.setattr(AuthorizationProfileAdminRepository, "list_rows", lambda self, *a, **k: profiles)
    return access_filter.administrativo_allowed_tabs_v1(_Session(), entity_id=1, user_id=193)


def _profile(tab, menu="administrativo", status="ativo", level="v2:exibir", key="adam_lider"):
    return {"key": key, "status": status, "menu_origin": menu, "tab_origin": tab, "authorization_level": level}


def test_perfil_com_aba_concreta_mostra_so_essa_aba(monkeypatch):
    assert _run(monkeypatch, [_profile("administrativo:adam")]) == frozenset({"adam"})


def test_perfil_todos_os_cabecalhos_nao_restringe(monkeypatch):
    assert _run(monkeypatch, [_profile("administrativo:todos")]) is None


def test_outro_menu_nao_conta_default_deny(monkeypatch):
    assert _run(monkeypatch, [_profile("agenda:todos", menu="agenda")]) == frozenset()


def test_perfil_sem_exibir_nao_conta_default_deny(monkeypatch):
    assert _run(monkeypatch, [_profile("administrativo:adam", level="v2:editar")]) == frozenset()


def test_perfil_inativo_nao_conta_default_deny(monkeypatch):
    assert _run(monkeypatch, [_profile("administrativo:adam", status="inativo")]) == frozenset()


def test_sem_funcoes_nega_todas_as_abas(monkeypatch):
    assert _run(monkeypatch, [], profile_keys=()) == frozenset()


def test_perfil_todos_os_menus_da_secao_abre_todas_as_abas(monkeypatch):
    # Funcao do Owner (Administradores do sistema): basta ela, sem nenhuma funcao local da entidade.
    monkeypatch.setattr(access_filter, "_menu_section_by_key_v1", lambda *a, **k: {"administrativo": "sistema"})
    assert _run(monkeypatch, [_profile("todos@sistema:todos", menu="todos@sistema")]) is None


def test_perfil_todos_os_menus_de_outra_secao_nao_abre_abas(monkeypatch):
    monkeypatch.setattr(access_filter, "_menu_section_by_key_v1", lambda *a, **k: {"administrativo": "sistema"})
    assert _run(monkeypatch, [_profile("todos@igreja:todos", menu="todos@igreja")]) == frozenset()


def test_perfil_todos_os_menus_inativo_ou_sem_exibir_nao_abre_abas(monkeypatch):
    monkeypatch.setattr(access_filter, "_menu_section_by_key_v1", lambda *a, **k: {"administrativo": "sistema"})
    for extra in ({"status": "inativo"}, {"level": "v2:editar"}):
        assert _run(monkeypatch, [_profile("todos@sistema:todos", menu="todos@sistema", **extra)]) == frozenset()
