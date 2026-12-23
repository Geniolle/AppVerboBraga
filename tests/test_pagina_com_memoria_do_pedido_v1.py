"""A pagina principal le menus, funcoes e perfis uma vez por pedido (request_cache), nunca entre pedidos."""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace

from appgenesis.routes.profile import page_handler
from appgenesis.services.request_cache import memo


def test_pagina_abre_a_memoria_so_durante_o_pedido(monkeypatch) -> None:
    reads: list[int] = []

    @memo("leitura_da_pagina_teste")
    def read(entity_id: int) -> int:
        reads.append(entity_id)
        return entity_id

    def fake_current_user(_request, _session):
        read(1)
        read(1)
        return None  # sem sessao iniciada: a rota termina logo no redirect

    monkeypatch.setattr(page_handler, "SessionLocal", lambda: nullcontext(SimpleNamespace()))
    monkeypatch.setattr(page_handler, "get_current_user", fake_current_user)

    response = page_handler.new_user_page(SimpleNamespace(session={}))
    assert response.status_code == 302
    assert reads == [1]

    # Pedido seguinte: volta a ler (uma permissao retirada deixa de valer).
    page_handler.new_user_page(SimpleNamespace(session={}))
    assert reads == [1, 1]

    # Fora da pagina a memoria esta desligada.
    read(1)
    read(1)
    assert reads == [1, 1, 1, 1]
