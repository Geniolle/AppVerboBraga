"""Scanner de livros no app: le, confirma e guarda com as regras do site. docs/specs/livraria-pos-v1.md (secção 6.5)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from appgenesis.models import BookstoreList, BookstoreProduct
from appgenesis.modules.bookstore import book_scan
from appgenesis.routes import mobile_bookstore_catalog, mobile_routes
from appgenesis.services import mobile_sessions

from test_livraria_base_v1 import (  # noqa: F401 - client e factory sao fixtures
    ADMIN, DE_OUTRA, IGREJA, OUTRA, SEM_PERFIL, VENDEDOR, client, factory,
)
from test_livraria_scanner_v1 import ISBN, _add, _names, _photo, _product, reader  # noqa: F401 - reader

API = "/api/mobile/v1/bookstore/catalogo"
HEAD = {"Authorization": "Bearer x"}


@pytest.fixture()
def enter(client, factory, monkeypatch):  # noqa: F811
    """Entra no app com esta pessoa."""
    monkeypatch.setattr(mobile_routes, "SessionLocal", factory)
    monkeypatch.setattr(mobile_bookstore_catalog, "SessionLocal", factory)

    def as_person(user_id, entity_id=IGREJA):
        actor = SimpleNamespace(
            entity_id=entity_id, entity_user_id=user_id, user_id=user_id, full_name="Teste",
            login_email=f"u{user_id}@x.pt")
        monkeypatch.setattr(mobile_sessions, "authenticate_access_token", lambda session, token: actor)
        return client

    return as_person


def _scan(app, back=True, front=None):
    files = {"capa": ("capa.jpg", front or _photo(), "image/jpeg")}
    if back:
        files["contracapa"] = ("contracapa.jpg", _photo(), "image/jpeg")
    return app.post(f"{API}/scanner", files=files, headers=HEAD)


def _save(app, **values):
    return app.post(f"{API}/livros", json={"title": "A Fé", "price": "10,50", **values}, headers=HEAD)


def _products(factory, entity_id=IGREJA):  # noqa: F811
    with factory() as session:
        return session.scalars(select(BookstoreProduct).where(BookstoreProduct.entity_id == entity_id)).all()


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nao-existe"}])
def test_sem_sessao_nada_responde(client, factory, monkeypatch, headers):  # noqa: F811
    monkeypatch.setattr(mobile_routes, "SessionLocal", factory)
    for answer in (
        client.post(f"{API}/scanner", files={"capa": ("c.jpg", _photo(), "image/jpeg")}, headers=headers),
        client.post(f"{API}/livros", json={"title": "A Fé", "price": "1"}, headers=headers),
    ):
        assert answer.status_code == 401 and answer.json()["detail"]["code"] == "SESSAO_TERMINADA"


def test_ler_confirmar_e_guardar(enter, factory, reader):  # noqa: F811
    _add(
        factory, BookstoreList(entity_id=IGREJA, kind="author", name="ana exemplo", is_active=True),
        BookstoreList(entity_id=IGREJA, kind="publisher", name="Editora Uma", is_active=True))
    category, = _add(factory, BookstoreList(entity_id=IGREJA, kind="category", name="Estudo", is_active=True))
    app = enter(ADMIN)
    start = app.get(API, headers=HEAD).json()
    assert start == {"books": [], "scanner": {"categories": [{"id": category, "name": "Estudo"}], "suppliers": []}}

    answer = _scan(app)
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    book = answer.json()
    assert (book["existing"], book["title"], book["isbn"], book["notes"]) == ("", "A Fé", ISBN, [])
    assert book["author"] == {"name": "ana exemplo", "similar": ""}
    assert book["publisher"] == {"name": "Editora Um", "similar": "Editora Uma"}
    assert _products(factory) == []  # ler nao grava

    saved = _save(
        app, author=book["author"]["name"], publisher=book["publisher"]["name"], category=category,
        isbn=book["isbn"], cover=book["cover"])
    assert saved.status_code == 200 and saved.json() == {"message": "A Fé guardado no catálogo."}
    row, = _products(factory)
    assert (row.title, row.isbn, str(row.price), row.category_id, row.is_active) == ("A Fé", ISBN, "10.50", category, True)
    assert row.cover_path.endswith(".webp")
    # O autor que existia nao se repete; a editora nova nasce com o livro.
    assert {name for kind, name in _names(factory) if kind in ("author", "publisher")} == {
        "ana exemplo", "Editora Uma", "Editora Um"}
    assert _scan(app).json() == {"existing": "1, A Fé"}


def test_o_que_o_servidor_recusa_nao_deixa_nada(enter, factory, reader, tmp_path):  # noqa: F811
    _add(factory, _product(isbn=ISBN))
    app = enter(ADMIN)
    for values in ({"isbn": ISBN}, {"price": "abc"}, {"title": " "}, {"cover": "data:image/webp;base64,%%%"},
                   {"cover": "data:image/webp;base64,YWJj"}, {"category": 999}):
        answer = _save(app, author="Autor Novo", **values)
        assert answer.status_code == 409 and answer.json()["detail"]["code"] == "LIVRO_RECUSADO", values
    assert len(_products(factory)) == 1 and ("author", "Autor Novo") not in _names(factory)
    assert list(tmp_path.glob("*.webp")) == []


@pytest.mark.parametrize("failure", [{"status": 500}, {"status": "timeout"}, {"stop": "refusal", "text": ""}])
def test_leitura_que_falha_diz_porque(enter, reader, failure):  # noqa: F811
    reader.update(failure)
    answer = _scan(enter(ADMIN))
    assert answer.status_code == 422 and answer.json()["detail"]["code"] == "LEITURA_RECUSADA"
    assert "segredo" not in answer.text


def test_ficheiro_que_nao_e_fotografia(enter, reader):  # noqa: F811
    assert _scan(enter(ADMIN), front=b"nada").status_code == 422
    assert reader["asked"] == []


@pytest.mark.parametrize("person", [VENDEDOR, SEM_PERFIL])
def test_sem_criar_nao_le_nem_grava(enter, factory, reader, person):  # noqa: F811
    app = enter(person)
    assert _scan(app).status_code == 403 and _save(app).status_code == 403
    assert reader["asked"] == [] and _products(factory) == []
    start = app.get(API, headers=HEAD)
    assert start.status_code == 403 or start.json()["scanner"] is None


def test_entidade_sem_o_modulo(enter, factory, reader):  # noqa: F811
    app = enter(DE_OUTRA, OUTRA)
    assert _scan(app).status_code == 403 and _save(app).status_code == 403
    assert reader["asked"] == [] and _products(factory, OUTRA) == []


def test_sem_servico_o_app_nao_mostra_o_scanner(enter, reader, monkeypatch):  # noqa: F811
    monkeypatch.setattr(book_scan, "is_enabled", lambda: False)
    app = enter(ADMIN)
    assert app.get(API, headers=HEAD).json()["scanner"] is None
    assert _scan(app).status_code == 422
