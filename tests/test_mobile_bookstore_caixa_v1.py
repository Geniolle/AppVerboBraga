"""Caixa da Livraria na API do app: sem token nada responde. docs/specs/livraria-pos-v1.md (secção App, etapa 3)."""

from __future__ import annotations

import pytest

from test_api_app_v1 import client, factory  # noqa: F401 - client e factory sao fixtures

API = "/api/mobile/v1/bookstore/caixa"
ENDPOINTS = [
    ("get", "", None),
    ("post", "/abrir", {"amount": 0}),
    ("post", "/movimento", {"kind": "reinforcement", "amount": 100, "notes": "troco"}),
    ("post", "/fechar", {"number": 1, "expected": 0, "pieces": {}}),
]


@pytest.mark.parametrize("method, path, body", ENDPOINTS)
def test_sem_token_a_caixa_recusa(client, method, path, body):  # noqa: F811
    response = client.request(method, f"{API}{path}", json=body)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SESSAO_TERMINADA"
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("method, path, body", ENDPOINTS)
def test_token_falso_a_caixa_recusa(client, method, path, body):  # noqa: F811
    response = client.request(method, f"{API}{path}", json=body, headers={"Authorization": "Bearer nao-existe"})
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SESSAO_TERMINADA"
