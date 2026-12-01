"""Condicao do perfil: 'todos_registos' ve todos; 'registo_utilizador' so os registos do proprio utilizador."""

from appgenesis.services import access_filter as af


class _S:
    def execute(self, *a, **k):
        class R:
            def scalar_one_or_none(self):
                return "default"

            def scalar(self):
                return 1001
        return R()


def _profiles(condicao):
    return [{"key": "agenda_user", "status": "ativo", "menu_origin": "agenda", "authorization_level": "v2:exibir", "condicao": condicao}]


def _patch(monkeypatch, condicao):
    monkeypatch.setattr(af, "_user_functions_v1", lambda *a, **k: (False, {"agenda_user"}, {"agenda_user"}))
    monkeypatch.setattr(af, "_menu_section_by_key_v1", lambda *a, **k: {})

    class _Repo:
        def __init__(self, *a, **k):
            pass

        def list_rows(self, *a, **k):
            return _profiles(condicao)

    monkeypatch.setattr(af, "AuthorizationProfileAdminRepository", _Repo)


def test_todos_registos_sees_all(monkeypatch):
    _patch(monkeypatch, "todos_registos")
    assert af.record_scope_for_menu_v1(_S(), entity_id=1, user_id=4, menu_key="agenda") == "todos"


def test_registo_utilizador_sees_only_own(monkeypatch):
    _patch(monkeypatch, "registo_utilizador")
    assert af.record_scope_for_menu_v1(_S(), entity_id=1, user_id=4, menu_key="agenda") == "proprio"


def test_no_profile_for_menu_gives_no_scope(monkeypatch):
    _patch(monkeypatch, "todos_registos")
    assert af.record_scope_for_menu_v1(_S(), entity_id=1, user_id=4, menu_key="musicas") == ""
