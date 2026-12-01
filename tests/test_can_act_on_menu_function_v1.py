"""Gate de Sessoes/Menu/Abas por funcao: nao depende do tipo de utilizador."""

from types import SimpleNamespace

from appgenesis.services import access_filter as af


class _Session:
    def __init__(self, system_type):
        self.system_type = system_type

    def execute(self, *_args, **_kwargs):
        return SimpleNamespace(scalar_one_or_none=lambda: self.system_type)


def test_legado_with_function_action_passes_without_admin(monkeypatch):
    monkeypatch.setattr(af, "resolve_menu_actions_v1", lambda *a, **k: frozenset({"exibir", "editar"}))
    assert af.can_act_on_menu_v1(_Session("legado"), user_id=4, entity_id=1, menu_key="sessoes", action="editar")


def test_user_without_function_action_is_blocked(monkeypatch):
    monkeypatch.setattr(af, "resolve_menu_actions_v1", lambda *a, **k: frozenset({"exibir"}))
    assert not af.can_act_on_menu_v1(_Session("owner"), user_id=2, entity_id=1, menu_key="sessoes", action="editar")
    assert not af.can_act_on_menu_v1(_Session("owner"), user_id=None, entity_id=1, menu_key="sessoes", action="exibir")
