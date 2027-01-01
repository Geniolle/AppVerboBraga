"""Scanner no app: busca do livro no site do fornecedor e capa do site. docs/specs/livraria-pos-v1.md (secção 6.5)."""

from __future__ import annotations

import pytest

from appgenesis.modules.bookstore import store_search
from appgenesis.modules.bookstore.catalog import CatalogError
from appgenesis.routes import mobile_bookstore_catalog, mobile_routes
from appgenesis.routes.bookstore import book_search

from test_livraria_base_v1 import client, factory  # noqa: F401,F811 - client e factory sao fixtures

API = "/api/mobile/v1/bookstore/catalogo"
ISBN = "9788501234567"
OTHER = "9788599999995"


def _found(title, isbns):
    return store_search.Found(title=title, url=f"https://loja.pt/{title}", image="", isbns=tuple(isbns))


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nao-existe"}])
def test_sem_sessao_a_busca_e_a_capa_nao_respondem(client, factory, monkeypatch, headers):  # noqa: F811
    monkeypatch.setattr(mobile_routes, "SessionLocal", factory)
    monkeypatch.setattr(mobile_bookstore_catalog, "SessionLocal", factory)
    search = client.post(f"{API}/procurar", json={"supplier": 1, "title": "A Fé"}, headers=headers)
    cover = client.post(f"{API}/capa-encontrada", json={"token": "x"}, headers=headers)
    assert search.status_code == 401
    assert cover.status_code == 401


def test_o_livro_com_o_mesmo_isbn_vai_primeiro():
    results = [_found("Outro", [OTHER]), _found("Este", [ISBN]), _found("Sem ISBN", [])]
    ordered = mobile_bookstore_catalog.order_by_isbn(results, "978-85-01-23456-7")
    assert [item.title for item in ordered] == ["Este", "Outro", "Sem ISBN"]


def test_sem_isbn_a_ordem_do_site_fica():
    results = [_found("B", [OTHER]), _found("A", [ISBN])]
    assert mobile_bookstore_catalog.order_by_isbn(results, "") == results


def test_capa_de_outra_entidade_nao_abre():
    token = book_search.cover_token(1001, "https://loja.pt/capa.jpg")
    with pytest.raises(CatalogError, match="Procure outra vez"):
        book_search.load_cover(1000, token)
