"""Ponto de venda em ecra inteiro: onde o script entra. O comportamento ve-se no browser. docs/specs/livraria-pos-v1.md"""

from __future__ import annotations

from appgenesis.modules.menus import MODULE_MENUS

from test_livraria_base_v1 import ADMIN, IGREJA, SEM_PERFIL, VENDEDOR, client, factory  # noqa: F401

OPENER = "/static/js/modules/bookstore/pos_open_v1.js"


def test_abre_em_ecra_inteiro_so_para_quem_ve_o_ponto_de_venda(client):  # noqa: F811
    client.get(f"/test-login/{ADMIN}/{IGREJA}")
    page = client.get("/livraria/catalogo").text
    route = MODULE_MENUS["livraria_pos"].route
    assert page.count(OPENER) == 1 and page.count(f'href="{route}"') == 2  # menu lateral e botao
    assert f'const PATH = "{route}";' in client.get(OPENER).text
    client.get(f"/test-login/{VENDEDOR}/{IGREJA}")
    assert OPENER in client.get("/users/new?menu=home").text
    client.get(f"/test-login/{SEM_PERFIL}/{IGREJA}")
    assert OPENER not in client.get("/users/new?menu=home").text


def test_o_ponto_de_venda_tem_o_botao_e_a_saida(client):  # noqa: F811
    client.get(f"/test-login/{VENDEDOR}/{IGREJA}")
    page = client.get("/livraria/pos").text
    assert "data-pos-fullscreen" in page and 'href="/users/new"' in page and OPENER not in page
