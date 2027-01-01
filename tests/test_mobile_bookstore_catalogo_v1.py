"""Catálogo da Livraria na API do app: só leitura e sem token nada responde. docs/specs/livraria-pos-v1.md (secção App, etapa 4)."""

from __future__ import annotations

import pytest

from test_api_app_v1 import client, factory  # noqa: F401 - client e factory sao fixtures

API = "/api/mobile/v1/bookstore/catalogo"


def test_sem_token_o_catalogo_recusa(client):  # noqa: F811
    response = client.get(API)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SESSAO_TERMINADA"
    assert response.headers["cache-control"] == "no-store"


def test_token_falso_o_catalogo_recusa(client):  # noqa: F811
    response = client.get(API, headers={"Authorization": "Bearer nao-existe"})
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SESSAO_TERMINADA"
