from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "new_user.html"


def _vista_leitura() -> str:
    # Bloco do modo leitura: do "profile-readonly" ate ao formulario de edicao.
    texto = TEMPLATE.read_text(encoding="utf-8")
    inicio = texto.index('<div class="profile-readonly">')
    fim = texto.index('<form', inicio)
    return texto[inicio:fim]


def test_leitura_desenha_os_tres_grupos_da_empresa():
    vista = _vista_leitura()
    assert '"dados_empresa", "dados_morada", "dados_organizativos"' in vista


def test_leitura_mostra_calendario_e_dias_sem_botoes_de_edicao():
    vista = _vista_leitura()
    assert 'company_organizational_data.calendario_ativo' in vista
    assert 'dados_empresa_config.calendario.pergunta' in vista
    assert 'dados_empresa_config.calendario.dias_titulo' in vista
    assert 'name="dias_de_culto"' not in vista
    assert 'name="calendario_ativo"' not in vista
