"""Scanner de Mercadorias no app: ler, confirmar e registar. docs/specs/mercadorias-v1.md

O servico de leitura e de mentira, mas o SDK e o verdadeiro (fixture `reader`).
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select

from appgenesis.models import SuppliesDocument, SuppliesList, SuppliesMovement, SuppliesSettings
from appgenesis.modules.supplies import scan
from appgenesis.modules.supplies.scan import KnownProduct, SeenItem, match_lines
from appgenesis.routes import mobile_routes
from appgenesis.services import mobile_sessions

from test_livraria_scanner_v1 import _photo, reader  # noqa: F401 - reader e fixture
from test_mercadorias_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, DE_OUTRA, IGREJA, OUTRA, PROFILES, SEM_PERFIL, VENDEDOR, client, factory,
)
from test_mercadorias_movimentos_v1 import ORIGIN, _stock, ids  # noqa: F401 - ids e fixture

API = "/api/mobile/v1/supplies/scanner"
HEAD = {"Authorization": "Bearer x"}


def _item(name, quantity=1, known=None, sure=True):
    return {"known": known, "name": name, "quantity": quantity, "sure": sure}


@pytest.fixture()
def enter(client, factory, ids, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mobile_routes, "SessionLocal", factory)

    def as_person(user_id, entity_id=IGREJA):
        actor = SimpleNamespace(
            entity_id=entity_id, entity_user_id=user_id, user_id=user_id, full_name="Teste",
            login_email=f"u{user_id}@x.pt")
        monkeypatch.setattr(mobile_sessions, "authenticate_access_token", lambda session, token: actor)
        return client

    return as_person


def _read(app, photos=1):
    return app.post(
        f"{API}/ler", files=[("fotos", (f"{n}.jpg", _photo(), "image/jpeg")) for n in range(photos)], headers=HEAD)


def _register(app, lines, direction="entry", **values):
    body = {"request_key": uuid4().hex, "direction": direction, "origin": "donation", "lines": lines, **values}
    return app.post(f"{API}/registar", json=body, headers=HEAD)


def _exit(app, ids, lines, **values):  # noqa: F811
    return _register(
        app, lines, "exit", reason=int(ids["motivo"]), department=int(ids["departamento"]), **values)


# ###################################################################################
# (1) COMPARAR
# ###################################################################################
def test_comparar_com_os_produtos():
    known = [KnownProduct(1, "Açúcar"), KnownProduct(2, "Feijão preto"), KnownProduct(3, "Detergente da loiça")]
    lines = match_lines([
        SeenItem(**_item("Açucar branco", 2, "Açúcar")),
        SeenItem(**_item("ACUCAR", 1)),
        SeenItem(**_item("Detergente loiça", 1, "Um nome inventado")),
        SeenItem(**_item("esponja", 1200)),
        SeenItem(**_item("Nada", 0)),
        SeenItem(**_item("  ", 3)),
    ], known)
    assert [(line.name, line.quantity, line.product and line.product.number, line.similar and line.similar.number)
            for line in lines] == [
        ("Açúcar", 3, 1, None), ("Detergente loiça", 1, None, 3), ("Esponja", 999, None, None)]
    assert [line.sure for line in lines] == [True, True, False]


# ###################################################################################
# (2) ABRIR E LER
# ###################################################################################
def test_abrir_mostra_stock_e_valores_iniciais(enter, factory, ids, reader):  # noqa: F811
    with factory() as session:
        row = session.get(SuppliesSettings, IGREJA)
        row.scan_reason_id, row.scan_department_id = int(ids["motivo"]), int(ids["departamento"])
        session.commit()
    start = enter(ADMIN).get(API, headers=HEAD).json()
    assert start["products"] == [{"number": 1, "name": "Arroz", "stock": 0}, {"number": 2, "name": "Massa", "stock": 0}]
    register = start["register"]
    assert register["scanner"] and register["can_create_products"] and register["max_photos"] == scan.MAX_PHOTOS
    assert register["defaults"] == {
        "origin": "donation", "reason_id": int(ids["motivo"]), "department_id": int(ids["departamento"])}
    with factory() as session:
        session.get(SuppliesList, int(ids["motivo"])).is_active = False
        session.commit()
    assert enter(ADMIN).get(API, headers=HEAD).json()["register"]["defaults"]["reason_id"] is None


def test_ler_nao_grava_e_manda_os_produtos_ao_servico(enter, factory, reader):  # noqa: F811
    reader["answer"] = {"items": [_item("Arroz agulha", 4, "Arroz"), _item("Sal", 2, sure=False)]}
    answer = _read(enter(ADMIN), photos=2)
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    assert answer.json() == {"lines": [
        {"product": 1, "name": "Arroz", "quantity": 4, "sure": True, "similar": None},
        {"product": None, "name": "Sal", "quantity": 2, "sure": False, "similar": None}]}
    content = json.loads(reader["asked"][0].content)["messages"][0]["content"]
    assert [part["type"] for part in content] == ["image", "image", "text"]
    assert '["Arroz", "Massa"]' in content[-1]["text"]
    assert _stock(factory) == {"Arroz": 0, "Massa": 0}


@pytest.mark.parametrize("change", [
    {"answer": {"items": []}}, {"status": 500}, {"status": "timeout"}, {"stop": "refusal", "text": ""}])
def test_leitura_que_falha_diz_porque(enter, reader, change):  # noqa: F811
    reader.update(change)
    answer = _read(enter(ADMIN))
    assert answer.status_code == 422 and answer.json()["detail"]["code"] == "LEITURA_RECUSADA"
    assert "segredo" not in answer.text


def test_fotografias_a_mais_ou_estragadas_nao_chegam_ao_servico(enter, reader):  # noqa: F811
    app = enter(ADMIN)
    assert _read(app, photos=scan.MAX_PHOTOS + 1).status_code == 422
    broken = app.post(f"{API}/ler", files={"fotos": ("a.jpg", b"nada", "image/jpeg")}, headers=HEAD)
    assert broken.status_code == 422 and reader["asked"] == []


# ###################################################################################
# (3) REGISTAR
# ###################################################################################
def test_entrada_com_produto_novo_e_depois_saida(enter, factory, ids):  # noqa: F811
    app = enter(ADMIN)
    with factory() as session:
        category = session.scalar(select(SuppliesList.id).where(SuppliesList.kind == "category"))
    key = uuid4().hex
    lines = [{"product": 1, "quantity": 4, "expires_on": "2027-06-01"},
             {"name": "Sal", "category": category, "quantity": 2}, {"name": "SAL", "category": category, "quantity": 1}]
    for _ in range(2):  # dois toques em Confirmar gravam uma vez, tambem com um produto novo
        answer = _register(app, lines, request_key=key)
        assert answer.status_code == 200 and answer.json() == {"message": "Entrada 1 registada."}
    assert _stock(factory) == {"Arroz": 4, "Massa": 0, "Sal": 3}

    answer = _exit(app, ids, [{"product": 1, "quantity": 3}])
    assert answer.json() == {"message": "Saída 2 registada."}
    assert _stock(factory)["Arroz"] == 1
    with factory() as session:
        entry, leaving = session.scalars(select(SuppliesDocument).order_by(SuppliesDocument.number)).all()
        assert (entry.origin, entry.created_by_user_id, leaving.kind) == ("donation", ADMIN, "exit")
        assert str(session.scalar(select(SuppliesMovement.expires_on).limit(1))) == "2027-06-01"


def test_o_que_o_servidor_recusa_nao_deixa_nada(enter, factory, ids):  # noqa: F811
    app = enter(ADMIN)
    new = {"name": "Sal", "quantity": 1}
    for answer, text in (
        (_register(app, [new]), "Escolha a categoria."),
        (_register(app, [{"name": "Arroz", "category": 1, "quantity": 1}]), "Arroz já existe"),
        (_register(app, []), "Junte pelo menos um produto."),
        (_register(app, [{"product": 99, "quantity": 1}]), "Escolha os produtos da lista."),
        (_register(app, [{"product": 1, "quantity": 1}], origin=""), "compra ou doação"),
        (_register(app, [{"product": 1, "quantity": 1}], request_key="x"), "formulário chegou incompleto"),
        (_exit(app, ids, [{"product": 1, "quantity": 1}]), "Não há stock suficiente"),
        (_exit(app, ids, [new]), "Sal não existe nos produtos"),
        (_register(app, [{"product": 1, "quantity": 1}], "exit"), "Escolha o motivo."),
    ):
        assert answer.status_code == 409, text
        assert answer.json()["detail"]["code"] == "MOVIMENTO_RECUSADO" and text in answer.json()["detail"]["message"]
    assert _stock(factory) == {"Arroz": 0, "Massa": 0}
    with factory() as session:
        assert session.scalars(select(SuppliesDocument)).all() == []


# ###################################################################################
# (4) ACESSO
# ###################################################################################
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nao-existe"}])
def test_sem_sessao_nada_responde(client, factory, monkeypatch, headers):  # noqa: F811
    monkeypatch.setattr(mobile_routes, "SessionLocal", factory)
    for answer in (
        client.get(API, headers=headers),
        client.post(f"{API}/ler", files={"fotos": ("a.jpg", _photo(), "image/jpeg")}, headers=headers),
        client.post(f"{API}/registar", json={"request_key": "x", "direction": "entry", "lines": []}, headers=headers),
    ):
        assert answer.status_code == 401


def test_so_com_exibir_ve_o_stock_e_nao_regista(enter, reader, monkeypatch):  # noqa: F811
    monkeypatch.setitem(PROFILES[0], "authorization_level", "v2:exibir")
    app = enter(VENDEDOR)
    start = app.get(API, headers=HEAD).json()
    assert start["register"] is None and len(start["products"]) == 2
    assert _read(app).status_code == 403 and _register(app, [{"product": 1, "quantity": 1}]).status_code == 403
    assert reader["asked"] == []


def test_regista_mas_nao_cria_produtos(enter, factory):  # noqa: F811
    app = enter(VENDEDOR)
    assert app.get(API, headers=HEAD).json()["register"]["can_create_products"] is False
    assert "criar produtos" in _register(app, [{"name": "Sal", "quantity": 1}]).json()["detail"]["message"]
    assert _register(app, [{"product": 1, "quantity": 1}]).status_code == 200
    assert _stock(factory)["Arroz"] == 1


@pytest.mark.parametrize("person,entity", [(SEM_PERFIL, IGREJA), (DE_OUTRA, OUTRA)])
def test_sem_perfil_ou_sem_modulo(enter, reader, person, entity):  # noqa: F811
    app = enter(person, entity)
    assert app.get(API, headers=HEAD).status_code == 403
    assert _read(app).status_code == 403 and _register(app, []).status_code == 403
    assert reader["asked"] == []


# ###################################################################################
# (5) DEFINICOES
# ###################################################################################
def test_valores_iniciais_mudam_se_nas_definicoes(client, factory, ids):  # noqa: F811
    def save(**values):
        return client.post(
            "/mercadorias/produtos?tab=definicoes", data={"dias_aviso": "30", **values}, headers=ORIGIN)

    assert save(origem="purchase", motivo=ids["motivo"], departamento=ids["departamento"]).status_code == 303
    page = client.get("/mercadorias/produtos?tab=definicoes").text
    assert '<option value="purchase" selected>Compra' in page
    assert f'<option value="{ids["departamento"]}" selected>' in page
    for wrong in ({"origem": "x"}, {"motivo": "999"}, {"departamento": "999"}):
        assert save(**wrong).status_code == 422
    with factory() as session:
        row = session.get(SuppliesSettings, IGREJA)
        assert (row.scan_origin, str(row.scan_reason_id), str(row.scan_department_id)) == (
            "purchase", ids["motivo"], ids["departamento"])
    assert save().status_code == 303
    with factory() as session:
        row = session.get(SuppliesSettings, IGREJA)
        assert (row.scan_origin, row.scan_reason_id, row.scan_department_id) == ("donation", None, None)
