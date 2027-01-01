"""Memoria de leituras por pedido: so ativa dentro de request_cache, nunca entre pedidos."""

from appgenesis.services.request_cache import (
    bypass_request_cache,
    clear_request_cache,
    ensure_request_cache,
    memo,
    request_cache,
)


class FakeSession:
    def execute(self, *args, **kwargs):  # pragma: no cover - marca a sessao
        raise AssertionError("nao deve ser chamada")

    def get_bind(self):  # pragma: no cover
        raise AssertionError("nao deve ser chamada")


def _counting(calls):
    @memo("leitura_teste")
    def read(session, entity_id, *, flag=False):
        calls.append((entity_id, flag))
        return {"entity_id": entity_id, "rows": [1, 2]}

    return read


def test_sem_pedido_nao_memoriza():
    calls = []
    read = _counting(calls)
    session = FakeSession()
    read(session, 1)
    read(session, 1)
    assert calls == [(1, False), (1, False)]


def test_dentro_do_pedido_memoriza_por_sessao_e_argumentos():
    calls = []
    read = _counting(calls)
    session = FakeSession()
    with request_cache():
        read(session, 1)
        read(session, 1)
        read(session, 2)
        read(session, 1, flag=True)
    assert calls == [(1, False), (2, False), (1, True)]


def test_sessoes_diferentes_nao_partilham_resultados():
    calls = []
    read = _counting(calls)
    with request_cache():
        read(FakeSession(), 1)
        read(FakeSession(), 1)
    assert len(calls) == 2


def test_nao_passa_de_um_pedido_para_outro():
    calls = []
    read = _counting(calls)
    session = FakeSession()
    with request_cache():
        read(session, 1)
    with request_cache():
        read(session, 1)
    assert len(calls) == 2


def test_quem_chama_nao_altera_a_memoria():
    session = FakeSession()

    @memo("mutavel")
    def read(session):
        return {"items": []}

    with request_cache():
        primeira = read(session)
        primeira["items"].append("alterado")
        segunda = read(session)
    assert segunda == {"items": []}


def test_bypass_desliga_a_memoria_no_bloco():
    calls = []
    read = _counting(calls)
    session = FakeSession()
    with request_cache():
        read(session, 1)
        with bypass_request_cache():
            read(session, 1)
            read(session, 1)
        read(session, 1)
    assert len(calls) == 3


def test_clear_esvazia_antes_de_reler():
    calls = []
    read = _counting(calls)
    session = FakeSession()
    with request_cache():
        read(session, 1)
        clear_request_cache()
        read(session, 1)
    assert len(calls) == 2


def test_erro_repoe_o_estado_anterior():
    calls = []
    read = _counting(calls)
    session = FakeSession()
    try:
        with request_cache():
            read(session, 1)
            raise RuntimeError("falha")
    except RuntimeError:
        pass
    read(session, 1)
    assert len(calls) == 2


def test_a_mesma_leitura_por_outro_repositorio_igual_vem_da_memoria() -> None:
    from types import SimpleNamespace

    from appgenesis.admin_subprocesses.repositories.functions_repository import FunctionsAdminRepository
    from appgenesis.services.request_cache import cached_request, memo

    reads: list[str] = []

    @memo("linhas_teste")
    def rows(repository, entity_id: int) -> int:
        reads.append(repr(repository))
        return entity_id

    @cached_request
    def page() -> None:
        for key in ("funcoes", "funcoes", "outra"):
            rows(FunctionsAdminRepository(SimpleNamespace(key=key)), 1)

    page()
    assert len(reads) == 2
    page()
    assert len(reads) == 4  # nunca passa de um pedido para outro


def test_resumos_dos_menus_leem_a_configuracao_uma_vez_por_pedido(monkeypatch):
    """As permissoes pedem estes resumos dezenas de vezes: a configuracao inteira so se le uma vez para cada um."""
    from appgenesis.services import access_filter as af

    reads = []
    section = {"value": "igreja"}

    def settings(session, entity_id):
        reads.append(entity_id)
        return [{"key": "Agenda", "sidebar_section_key": section["value"],
                 "process_visible_field_rows": [{"header_key": f"aba_{entity_id}"}]},
                {"key": "outro", "menu_config": {"query_tabs": [{"key": "consulta"}]}}]

    monkeypatch.setattr("appgenesis.menu_settings.get_sidebar_menu_settings", settings)
    session = FakeSession()
    with request_cache():
        for _ in range(5):
            assert af._menu_section_by_key_v1(session, 1)["agenda"] == "igreja"
            assert af._menu_tab_keys_v1(session, 1, "agenda") == {"aba_1"}
            assert af._menu_tab_keys_v1(session, 1, "outro") == {"consulta"}
            assert af._menu_tab_keys_v1(session, 1, "nao_existe") == set()
        assert reads == [1, 1]
        # Cada entidade tem os seus menus, e quem recebe o resultado nao altera a memoria.
        assert af._menu_tab_keys_v1(session, 2, "agenda") == {"aba_2"}
        af._menu_tab_keys_v1(session, 1, "agenda").add("intruso")
        assert af._menu_tab_keys_v1(session, 1, "agenda") == {"aba_1"}
        # Depois do bloqueio (memoria esvaziada) e no pedido seguinte le-se o estado real.
        section["value"] = "geral"
        clear_request_cache()
        assert af._menu_section_by_key_v1(session, 1)["agenda"] == "geral"
    section["value"] = "sistema"
    with request_cache():
        assert af._menu_section_by_key_v1(session, 1)["agenda"] == "sistema"


def test_ensure_abre_so_quando_falta_e_fecha_no_fim():
    calls = []
    read = _counting(calls)
    session = FakeSession()
    with ensure_request_cache():
        read(session, 1)
        read(session, 1)
    assert len(calls) == 1
    read(session, 1)
    assert len(calls) == 2
    with request_cache():
        read(session, 1)
        with ensure_request_cache():
            read(session, 1)
        read(session, 1)
    assert len(calls) == 3


def test_o_acesso_das_gravacoes_usa_memoria_e_a_gravacao_nao(monkeypatch):
    """Sem a memoria, cada gravacao na Livraria, na Cantina e em Mercadorias demorava perto de 30 segundos."""
    from appgenesis.routes.bookstore import access

    calls = []
    read = _counting(calls)

    def fake(session, *_args):
        read(session, 1)
        read(session, 1)
        return "acesso"

    monkeypatch.setattr(access, "_read_access", fake)
    session = FakeSession()
    assert access.access_for(session, {"id": 1}, 1, "mercadorias_movimentos") == "acesso"
    assert len(calls) == 1
    read(session, 1)
    assert len(calls) == 2
