"""Ponto de venda e caixa na API do app: sem token nada responde. docs/specs/livraria-pos-v1.md (secção App)."""

from __future__ import annotations

import pytest

from test_api_app_v1 import client, factory  # noqa: F401 - client e factory sao fixtures

API = "/api/mobile/v1/bookstore/pos"
ENDPOINTS = [
    ("get", "/estado", None),
    ("post", "/venda", {"request_id": "3f2a1b4c-5d6e-4f70-8a9b-0c1d2e3f4a5b", "lines": [{"book": 1, "quantity": 1, "price": 100}], "payments": [{"method": 1, "amount": 100}]}),
    ("post", "/abrir", {"amount": 0}),
    ("post", "/movimento", {"kind": "reinforcement", "amount": 0, "notes": ""}),
    ("post", "/fechar", {"number": 1, "expected": 0, "pieces": {}}),
]


@pytest.mark.parametrize("method, path, body", ENDPOINTS)
def test_sem_token_o_pos_recusa(client, method, path, body):  # noqa: F811
    response = client.request(method, f"{API}{path}", json=body)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SESSAO_TERMINADA"
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("method, path, body", ENDPOINTS)
def test_token_falso_o_pos_recusa(client, method, path, body):  # noqa: F811
    headers = {"Authorization": "Bearer nao-existe"}
    response = client.request(method, f"{API}{path}", json=body, headers=headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SESSAO_TERMINADA"
