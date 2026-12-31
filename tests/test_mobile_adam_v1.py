"""Adam no app: o token do aparelho em vez do cookie, com as permissões do site. docs/specs/adam-app-v1.md"""

from __future__ import annotations

import pytest

import test_api_app_v1 as base
from appgenesis.domains.adam import context, execution, process_guide, user_creation
from appgenesis.models import Department
from appgenesis.routes import adam as adam_routes
from appgenesis.services.entity_menu_data import set_entity_menu_data

factory, client = base.factory, base.client
ADAM = f"{base.API}/adam"


@pytest.fixture()
def adam(factory, monkeypatch):
    """O líder tem o perfil Adam; o colaborador não. A entidade 1 tem o Adam ativo."""
    profile = {"key": "p_adam", "status": "ativo", "menu_origin": "adam", "tab_origin": "adam:todos", "authorization_level": "v2:exibir"}
    functions = [{**row, "authorization_profiles": [*row["authorization_profiles"], "p_adam"]} if row["key"] == "f_lid" else row
                 for row in base.FUNCTIONS]
    monkeypatch.setattr(base.access_filter.FunctionsAdminRepository, "list_rows", lambda self, s, context=None: functions)
    monkeypatch.setattr(base.access_filter.AuthorizationProfileAdminRepository, "list_rows",
                        lambda self, s, context=None: [*base.PROFILES, profile])
    monkeypatch.setattr(adam_routes, "SessionLocal", factory)

    def enable(value=True, execution=False, voice=False):
        with factory() as session:
            set_entity_menu_data(session, 1, "adam", "settings", {"enabled": value, "execution": execution, "voice": voice})
            session.commit()

    enable()
    return enable


def _headers(client, user):
    return base._auth(base._login(client, user).json())


def test_so_aparece_a_quem_tem_o_perfil_e_com_o_adam_ativo(client, adam):
    leader, member = _headers(client, base.LIDER), _headers(client, base.COLABORADOR)
    status = client.get(f"{ADAM}/status", headers=leader).json()
    assert status["available"] and status["capabilities"] and not any(item["writes"] for item in status["capabilities"])
    assert set(status["suggestions"]) <= {item["key"] for item in status["capabilities"]}
    assert client.get(f"{ADAM}/status", headers=member).json() == {
        "available": False, "voice": False, "capabilities": [], "suggestions": [], "history": []}
    adam(False)
    assert client.get(f"{ADAM}/status", headers=leader).json()["available"] is False


def test_o_microfone_segue_a_opcao_de_voz_do_site(client, adam):
    leader = _headers(client, base.LIDER)
    assert client.get(f"{ADAM}/status", headers=leader).json()["voice"] is False
    adam(voice=True)
    assert client.get(f"{ADAM}/status", headers=leader).json()["voice"] is True


def test_sem_token_nada_responde_e_a_configuracao_fica_no_site(client, adam):
    for method, path, body in (("get", "status", None), ("get", "form?capability=process.guide", None),
                               ("post", "ask", {"message": "ajuda"}), ("post", "confirm", {"confirmation": "x" * 20})):
        response = client.request(method, f"{ADAM}/{path}", json=body)
        assert response.status_code == 401 and response.json()["detail"]["code"] == "SESSAO_TERMINADA"
    assert client.post(f"{ADAM}/settings", json={"enabled": True}, headers=_headers(client, base.LIDER)).status_code == 404


def test_erros_vem_no_formato_do_app(client, adam):
    response = client.get(f"{ADAM}/form", params={"capability": "process.guide"}, headers=_headers(client, base.COLABORADOR))
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "PEDIDO_RECUSADO" and response.json()["detail"]["message"]


def test_a_ajuda_fala_dos_botoes_do_app(client, adam):
    reply = client.post(f"{ADAM}/ask", json={"message": "Como funciona a Escala?"}, headers=_headers(client, base.LIDER)).json()
    assert reply["state"] == "VALIDADO", reply
    assert "no Menu, toque em «+»" in reply["message"] and "menu lateral" not in reply["message"]


@pytest.fixture()
def admin(client, adam, monkeypatch):
    """Administrador com escrita ligada. O que se prova aqui é o caminho do app: token, entidade e pessoa."""
    adam(True, execution=True)
    monkeypatch.setattr(context, "is_entity_admin_v1", lambda *a, **k: True)
    monkeypatch.setattr(context, "resolve_visible_menu_keys_v1", lambda *a: {"administrativo", "sessoes"})
    monkeypatch.setattr(context, "can_act_on_menu_v1", lambda *a, **k: True)
    monkeypatch.setattr(execution, "transport_enabled", lambda: False)
    headers = _headers(client, base.ADMIN)

    def post(path, **body):
        response = client.post(f"{ADAM}/{path}", json=body, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    return post


def test_alterar_so_grava_depois_de_confirmar_e_uma_vez(admin, factory):
    def created():
        with factory() as session:
            return [row.entity_id for row in session.query(Department).filter_by(name="Jovens")]

    params = {"name": "Jovens", "description": "Teste"}
    cancelled = admin("ask", message="", capability="department.create", params=params)
    assert cancelled["state"] == "AGUARDANDO_CONFIRMACAO" and cancelled["lines"] and created() == []
    assert admin("confirm", confirmation=cancelled["confirmation"], cancel=True)["state"] == "CANCELADO"
    assert created() == []
    plan = admin("ask", message="", capability="department.create", params=params)
    assert admin("confirm", confirmation=plan["confirmation"])["state"] == "CONCLUIDO"
    assert created() == [1]
    assert admin("confirm", confirmation=plan["confirmation"])["state"] == "BLOQUEADO"
    assert created() == [1]


def test_criar_utilizador_recebe_a_pessoa_e_a_entidade_do_token(admin, monkeypatch):
    from types import SimpleNamespace

    calls = []
    monkeypatch.setattr(user_creation, "execute_create_user",
                        lambda **values: calls.append(values) or SimpleNamespace(kind="blocked"))
    plan = admin("ask", message="", capability="user.create",
                 params={"name": "Pessoa Nova", "email": "nova@example.com", "phone": "910000001"})
    assert plan["state"] == "AGUARDANDO_CONFIRMACAO", plan
    assert admin("confirm", confirmation=plan["confirmation"])["state"] == "BLOQUEADO"
    call = calls[0]
    assert call["selected_entity_id"] == 1 and call["pending_only"] and call["request"] is not None
    assert {key: call["actor_user"][key] for key in ("id", "full_name", "login_email")} == {
        "id": base.ADMIN, "full_name": "Administrador Teste", "login_email": "u3@x.pt"}


@pytest.mark.parametrize("key,expected", [
    ("tesouraria", "Resposta do site. Este menu só está disponível no site."),
    ("meu_perfil", "Toque na sua foto, no cabeçalho, e abra «Atualizar os meus dados»."),
])
def test_menu_que_nao_abre_no_app_avisa(monkeypatch, key, expected):
    from types import SimpleNamespace

    from appgenesis.services import mobile_views

    monkeypatch.setattr(mobile_views, "app_record_menu_keys", lambda *a: set())
    monkeypatch.setattr(process_guide, "_guide", lambda *a: {"state": "VALIDADO", "message": "Resposta do site."})
    ctx = SimpleNamespace(app=True, user_id=1, email="x", entity_id=1)
    assert process_guide.guide(None, ctx, {"key": key, "label": "X"})["message"] == expected
