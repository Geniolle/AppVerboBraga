import pytest
from fastapi.testclient import TestClient
from appgenesis.app import create_app
from appgenesis.routes import adam as routes
from appgenesis.domains.adam import context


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
