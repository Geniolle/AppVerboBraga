import pytest
from fastapi.testclient import TestClient
from appgenesis.app import create_app
from appgenesis.routes import adam as routes
from appgenesis.domains.adam import context, diagnostics


def test_http_rejects_anonymous_and_cross_origin():
    client = TestClient(create_app())
    assert client.get("/api/adam/status").status_code == 401
    assert client.post("/api/adam/ask", json={"message":"ajuda"}, headers={"origin":"https://other.invalid"}).status_code == 403
    assert client.post("/api/adam/settings", json={"enabled": True}, headers={"origin":"http://testserver"}).status_code == 401


def test_schema_rejects_entity_injection():
    client = TestClient(create_app())
    response = client.post("/api/adam/ask", headers={"origin":"http://testserver"},
                           json={"message":"ajuda", "entity_id": 1001})
    assert response.status_code == 422


def test_context_disallows_unlinked_entity(monkeypatch):
    monkeypatch.setattr(context, "get_current_user", lambda *args: {"id": 7, "login_email": "a@example.invalid"})
    monkeypatch.setattr(context, "get_session_entity_id", lambda *args: 10)
    monkeypatch.setattr(context, "get_user_entity_permissions", lambda *args: {
        "selected_entity_id": 10, "allowed_data_entity_ids": {20}})
    with pytest.raises(Exception) as caught:
        context.load_context(None, None)
    assert caught.value.status_code == 403


def test_routes_integrated_in_application():
    paths = create_app().openapi()["paths"]
    assert "/api/adam/ask" in paths and "/api/adam/confirm" in paths
    assert routes.Ask(message="ajuda").capability is None


def test_collaborator_options_are_entity_scoped(monkeypatch):
    import json
    from contextlib import nullcontext
    from types import SimpleNamespace

    statements = []

    class Rows:
        def all(self):
            return [(17, "Ana Silva", 170), (19, "Bruno Costa", 190)]

    class Session:
        def execute(self, statement):
            statements.append(statement)
            return Rows()

    monkeypatch.setattr(routes, "SessionLocal", lambda: nullcontext(Session()))
    monkeypatch.setattr(routes, "load_context", lambda *args: SimpleNamespace(entity_id=1001))
    monkeypatch.setattr(diagnostics, "diagnosis_member_ids", lambda session, ctx: None)
    monkeypatch.setattr(routes.service, "status", lambda *args: {
        "available": True, "capabilities": [{"fields": ["user"]}],
    })

    response = routes.adam_collaborators(None)
    assert response.headers["Cache-Control"] == "no-store"
    assert json.loads(response.body) == {"collaborators": [
        {"id": "17", "label": "Ana Silva (#17)"},
        {"id": "19", "label": "Bruno Costa (#19)"},
    ]}
    statement = str(statements[0])
    assert "entity_users.entity_id = :entity_id_1" in statement
    assert 1001 in statements[0].compile().params.values()
    assert "entity_members.is_collaborator IS true" in statement


def test_collaborator_options_require_a_permitted_user_action(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from fastapi import HTTPException

    class Session:
        def execute(self, statement):
            raise AssertionError("A lista não deve ser consultada sem permissão")

    monkeypatch.setattr(routes, "SessionLocal", lambda: nullcontext(Session()))
    monkeypatch.setattr(routes, "load_context", lambda *args: SimpleNamespace(entity_id=1001))
    monkeypatch.setattr(routes.service, "status", lambda *args: {
        "available": True, "capabilities": [{"fields": ["name"]}],
    })

    with pytest.raises(HTTPException) as caught:
        routes.adam_collaborators(None)
    assert caught.value.status_code == 403

def test_leader_sees_only_led_teams_even_without_scope_param(monkeypatch):
    import json
    from contextlib import nullcontext
    from types import SimpleNamespace

    class Rows:
        def all(self):
            return [(17, "Ana Silva", 170), (19, "Bruno Costa", 190)]

    class Session:
        def execute(self, statement):
            return Rows()

    monkeypatch.setattr(routes, "SessionLocal", lambda: nullcontext(Session()))
    monkeypatch.setattr(routes, "load_context", lambda *args: SimpleNamespace(entity_id=1001, admin=False))
    monkeypatch.setattr(routes.service, "status", lambda *args: {
        "available": True, "capabilities": [{"fields": ["user"]}],
    })
    monkeypatch.setattr(diagnostics, "diagnosis_member_ids", lambda session, ctx: {190})
    monkeypatch.setattr(routes, "list_member_departments",
                        lambda session, *, entity_id, entity_member_id: [("Crianças", "Colaborador")])

    response = routes.adam_collaborators(None)
    assert json.loads(response.body) == {"collaborators": [{"id": "19", "label": "Bruno Costa (#19)"}]}
    response = routes.adam_collaborators(None, scope="todos")
    assert json.loads(response.body) == {"collaborators": [{"id": "19", "label": "Bruno Costa (#19)"}]}


def test_unknown_commit_and_technical_error_are_structured(monkeypatch, caplog):
    import json
    from contextlib import nullcontext
    class Session:
        def rollback(self):
            pass
        def commit(self):
            raise RuntimeError("sensitive-example")
    monkeypatch.setattr(routes, "SessionLocal", lambda: nullcontext(Session()))
    monkeypatch.setattr(routes, "_transaction_context", lambda *args: None)
    response = routes._mutation(None, lambda *args: {"state":"CONCLUIDO"})
    assert json.loads(response.body)["state"] == "RESULTADO_DESCONHECIDO"
    def fail(*args):
        raise RuntimeError("sensitive-example")
    response = routes._mutation(None, fail)
    assert json.loads(response.body)["state"] == "ERRO_TECNICO"
    assert "sensitive-example" not in response.body.decode()
    assert "sensitive-example" not in caplog.text


def test_department_options_include_inactive_only_when_asked(monkeypatch):
    import json
    from types import SimpleNamespace

    rows = [{"label": "Louvor", "status": "ativo"}, {"label": "Teste Inativo", "status": "inativo"}]
    monkeypatch.setattr(routes, "SessionLocal", lambda: __import__("contextlib").nullcontext(object()))
    monkeypatch.setattr(routes, "load_context", lambda *args: SimpleNamespace(entity_id=1001))
    monkeypatch.setattr(routes.service, "status", lambda *args: {
        "available": True, "capabilities": [{"fields": ["department"]}],
    })
    monkeypatch.setattr(routes, "visible_departments", lambda *args: rows)

    active = json.loads(routes.adam_departments(None).body)["departments"]
    everyone = json.loads(routes.adam_departments(None, include_inactive=True).body)["departments"]
    assert [d["label"] for d in active] == ["Louvor"]
    assert [d["label"] for d in everyone] == ["Louvor", "Teste Inativo"]


def test_collaborator_options_filter_by_department_when_asked(monkeypatch):
    import json
    from contextlib import nullcontext
    from types import SimpleNamespace

    class Rows:
        def all(self):
            return [(17, "Ana Silva", 170), (19, "Bruno Costa", 190)]

    class Session:
        def execute(self, statement):
            return Rows()

    links = {170: [("Louvor", "Líder")], 190: [("Crianças", "Colaborador")]}
    monkeypatch.setattr(routes, "SessionLocal", lambda: nullcontext(Session()))
    monkeypatch.setattr(routes, "load_context", lambda *args: SimpleNamespace(entity_id=1001))
    monkeypatch.setattr(routes.service, "status", lambda *args: {
        "available": True, "capabilities": [{"fields": ["user"]}],
    })
    monkeypatch.setattr(routes, "list_member_departments",
                        lambda session, *, entity_id, entity_member_id: links[entity_member_id])
    monkeypatch.setattr(diagnostics, "diagnosis_member_ids", lambda session, ctx: None)

    response = routes.adam_collaborators(None, department="louvor")
    assert json.loads(response.body) == {"collaborators": [{"id": "17", "label": "Ana Silva (#17)"}]}


def test_context_is_read_again_after_the_lock_and_kept_in_memory(monkeypatch):
    """Depois do bloqueio lê o estado atual, uma só vez por leitura repetida."""
    from types import SimpleNamespace
    from appgenesis.services.request_cache import memo, request_cache

    class Session:
        def execute(self, *args):
            raise AssertionError("não usado")

        def get_bind(self):
            return None

    state = {"allowed": True, "reads": 0}

    @memo("test_adam_permission")
    def permission(session):
        state["reads"] += 1
        return state["allowed"]

    def load(request, session):
        permission(session)
        return SimpleNamespace(entity_id=10, user_id=7, allowed=permission(session))

    monkeypatch.setattr(routes, "load_context", load)
    # A permissão é retirada por outro pedido enquanto este espera pelo bloqueio.
    monkeypatch.setattr(routes.service, "_lock", lambda *args: state.update(allowed=False))
    with request_cache():
        assert routes._transaction_context(None, Session()).allowed is False
        assert state["reads"] == 2
